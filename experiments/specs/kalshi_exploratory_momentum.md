# Preliminary Kalshi hourly momentum screen

Before inspecting the result: select lexicographically first ticker per NBA event;
use only bars with valid non-crossed bid/ask and nonzero volume. At hourly close,
compare the current midpoint with the previous hour: go long YES on a rise and
short YES on a fall. Cross the current displayed ask/bid and exit by crossing the
next hour's bid/ask. Require consecutive hourly closes. Record mean P&L per
contract and positive fraction before fees. This single fixed rule is a data and
execution sanity check, not a selection contest or confirmatory trial.

Caveats: zero-latency entry at the same bar close is optimistic; hourly OHLC is
not an executable order-book history, no fills, queue position, impact or fees
are modeled; overlapping trades and complementary markets are dependent. Sample
is limited to the most recent archived KXNBAGAME markets and may be postseason.
No holdout, uncertainty estimate, profitability or real-world edge claim is made.
