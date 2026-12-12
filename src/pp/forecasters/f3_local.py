"""Optional frozen local Yes/No logit readout with reusable prefix KV state."""

import copy
from pathlib import Path

import numpy as np
import pandas as pd

from pp.calibration import IdentityCalibrator, PlattCalibrator
from pp.forecasters.base import ForecasterUnavailable, register
from pp.forecasters.f2_jev import forecast_text
from pp.llm.cache import ResponseCache

DEFAULT_MODEL = "Qwen/Qwen2.5-0.5B-Instruct"
# Upstream does not publish a precise training cutoff. Unknown is fail-closed.
MODEL_TRAINING_CUTOFFS = {DEFAULT_MODEL: None}
SYSTEM = "Forecast binary contracts using only the supplied as-of information.\n"


def contamination_flags(rows, cutoff):
    if cutoff is None or "created_ts" not in rows:
        return np.ones(len(rows), dtype=bool)
    created = pd.to_datetime(rows.created_ts, utc=True, errors="coerce")
    return (created.isna() | (created <= pd.to_datetime(cutoff, utc=True))).to_numpy()


class LocalDecisionModel:
    def __init__(
        self,
        model_id=DEFAULT_MODEL,
        device="auto",
        batch_size=4,
        *,
        model=None,
        tokenizer=None,
        revision=None,
    ):
        try:
            import torch
            from transformers import AutoModelForCausalLM, AutoTokenizer
        except ImportError:
            raise ForecasterUnavailable("Install prediction-portfolio[local] for F3") from None
        if batch_size < 1:
            raise ValueError("batch_size must be positive")
        self.torch = torch
        self.model_id, self.batch_size = model_id, batch_size
        if device == "auto":
            device = (
                "cuda"
                if torch.cuda.is_available()
                else "mps"
                if torch.backends.mps.is_available()
                else "cpu"
            )
        dtype = torch.float32 if device == "cpu" else torch.float16
        if model is None and model_id != DEFAULT_MODEL:
            raise ForecasterUnavailable("Model license must be reviewed before use; see MODELS.md")
        self.tokenizer = (
            tokenizer
            if tokenizer is not None
            else AutoTokenizer.from_pretrained(model_id, revision=revision, trust_remote_code=False)
        )
        self.tokenizer.padding_side = "right"
        if self.tokenizer.pad_token_id is None:
            self.tokenizer.pad_token = self.tokenizer.eos_token
        self.model = (
            model
            if model is not None
            else AutoModelForCausalLM.from_pretrained(
                model_id, revision=revision, torch_dtype=dtype, trust_remote_code=False
            )
        )
        self.model.to(device=device, dtype=dtype).eval()
        self.device = device
        self.revision = getattr(self.model.config, "_commit_hash", None) or revision
        if self.revision is None:
            # In-memory test models are not persisted by F3Forecaster.
            self.revision = "in-memory"
        self.dtype = str(dtype)
        self.yes_ids = self._ids([" Yes", "Yes", " yes"])
        self.no_ids = self._ids([" No", "No", " no"])
        if set(self.yes_ids) & set(self.no_ids):
            raise ValueError("Yes/No token sets overlap")
        self.prefix_ids = None

    def _ids(self, variants):
        tokens = [self.tokenizer.encode(s, add_special_tokens=False) for s in variants]
        if any(not t for t in tokens):
            raise ValueError("empty decision token")
        # Explicitly check single-token status; specified fallback is first token.
        self.single_token_variants = getattr(self, "single_token_variants", {})
        self.single_token_variants.update({s: len(t) == 1 for s, t in zip(variants, tokens)})
        return sorted({t[0] for t in tokens})

    def encode_state(self, context_text):
        torch = self.torch
        self.prefix_ids = self.tokenizer.encode(
            SYSTEM + context_text + "\n", add_special_tokens=False
        )
        self._check_length(len(self.prefix_ids) + 1)
        inputs = torch.tensor([self.prefix_ids], device=self.device)
        with torch.inference_mode():
            self.past = self.model(
                input_ids=inputs, attention_mask=torch.ones_like(inputs), use_cache=True
            ).past_key_values
        return self

    def _check_length(self, length):
        limit = getattr(self.model.config, "max_position_embeddings", None)
        limit = limit or getattr(self.model.config, "n_positions", 32768)
        if length > limit:
            raise ValueError("local context exceeds model limit; no silent truncation")

    def _expand_past(self, batch):
        past = copy.deepcopy(self.past)
        if hasattr(past, "batch_repeat_interleave"):
            past.batch_repeat_interleave(batch)
            return past
        return tuple(tuple(t.repeat_interleave(batch, dim=0) for t in layer) for layer in past)

    def decide(self, questions, *, use_cache=True):
        if self.prefix_ids is None:
            raise ValueError("encode_state must be called first")
        torch = self.torch
        output = []
        for start in range(0, len(questions), self.batch_size):
            suffixes = [
                self.tokenizer.encode(f"Question: {q}\nAnswer Yes or No:", add_special_tokens=False)
                for q in questions[start : start + self.batch_size]
            ]
            sequences = suffixes if use_cache else [self.prefix_ids + s for s in suffixes]
            lengths = [len(s) for s in sequences]
            prefix_len = len(self.prefix_ids) if use_cache else 0
            self._check_length(prefix_len + max(lengths))
            ids = torch.full(
                (len(sequences), max(lengths)),
                self.tokenizer.pad_token_id,
                dtype=torch.long,
                device=self.device,
            )
            mask = torch.zeros_like(ids)
            for i, seq in enumerate(sequences):
                ids[i, : len(seq)] = torch.tensor(seq, device=self.device)
                mask[i, : len(seq)] = 1
            attention = torch.cat(
                [
                    torch.ones((len(sequences), prefix_len), dtype=torch.long, device=self.device),
                    mask,
                ],
                dim=1,
            )
            kwargs = {"past_key_values": self._expand_past(len(sequences))} if use_cache else {}
            with torch.inference_mode():
                logits = self.model(
                    input_ids=ids, attention_mask=attention, use_cache=False, **kwargs
                ).logits
                last = logits[
                    torch.arange(len(sequences), device=self.device),
                    torch.tensor(lengths, device=self.device) - 1,
                ].float()
                pair = torch.stack(
                    [
                        torch.logsumexp(last[:, self.yes_ids], dim=1),
                        torch.logsumexp(last[:, self.no_ids], dim=1),
                    ],
                    dim=1,
                )
                self.last_raw_logits = pair.cpu().numpy()
                output.extend(torch.softmax(pair, dim=1)[:, 0].cpu().tolist())
        return np.array(output, dtype=float)


@register("f3_local")
class F3Forecaster:
    requires_external = True

    def __init__(
        self,
        model_id=DEFAULT_MODEL,
        *,
        decision_model=None,
        cache_dir="data/cache/f3",
        training_cutoff=None,
    ):
        self.model_id, self.decision_model = model_id, decision_model
        self.cache = ResponseCache(Path(cache_dir) / model_id)
        self.training_cutoff = training_cutoff or MODEL_TRAINING_CUTOFFS.get(model_id)
        self.calibrator = IdentityCalibrator()

    def _model(self):
        if self.decision_model is None:
            self.decision_model = LocalDecisionModel(self.model_id)
        return self.decision_model

    def raw_scores(self, rows):
        if rows.empty:
            return np.array([], dtype=float)
        model = self._model()
        scores = []
        # Group identical as-of state to encode it once, then batch typed questions.
        requests = []
        for _, row in rows.iterrows():
            context = f"As of: {row['snapshot_ts']}"
            question = forecast_text(row) + "Will the contract resolve YES?"
            request = {
                "provider": "f3",
                "model_version": f"{self.model_id}@{model.revision}",
                "endpoint": "local-yes-no-v1",
                "request_body": {
                    "context": context,
                    "question": question,
                    "system": SYSTEM,
                    "dtype": model.dtype,
                    "device": model.device,
                },
            }
            requests.append((context, question, request))
            hit = self.cache.get(request)
            scores.append(None if hit is None else hit["response"]["p"])
        groups = {}
        for i, (context, question, request) in enumerate(requests):
            if scores[i] is None:
                groups.setdefault(context, []).append(i)
        for context, indices in groups.items():
            model.encode_state(context)
            # Limit each call so raw logits correspond to every returned probability.
            for start in range(0, len(indices), model.batch_size):
                batch = indices[start : start + model.batch_size]
                probs = model.decide([requests[i][1] for i in batch])
                for j, (i, p) in enumerate(zip(batch, probs)):
                    scores[i] = float(p)
                    try:
                        self.cache.put(
                            requests[i][2],
                            {"p": float(p), "logits": model.last_raw_logits[j].tolist()},
                        )
                    except FileExistsError:
                        scores[i] = self.cache.get(requests[i][2])["response"]["p"]
        return np.array(scores, dtype=float)

    def fit(self, history):
        if not history.empty:
            self.calibrator = PlattCalibrator().fit(
                self.raw_scores(history), history.outcome.to_numpy(float)
            )
        return self

    def predict(self, current):
        self.contaminated_ = contamination_flags(current, self.training_cutoff)
        return self.calibrator.predict(self.raw_scores(current))


def precompute(path, model_id, limit):
    if limit < 1:
        raise ValueError("limit must be positive")
    rows = pd.read_parquet(path).head(limit)
    return F3Forecaster(model_id).raw_scores(rows)
