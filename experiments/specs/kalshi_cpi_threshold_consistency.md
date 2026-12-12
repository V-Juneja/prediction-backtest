# Adaptive exploratory CPI threshold consistency

After prior screens and weather quote-sum anomalies, check archived KXCPI events
with explicitly parsed "increases by more than X%" YES rules. Within the same
event, a higher-threshold YES implies a lower-threshold YES. On a matched hourly
candle close, compare higher threshold YES bid against lower threshold YES ask;
record the maximum apparent crossed amount per event/hour. Both bars must have
valid noncrossed quotes and positive volume. Do not use timestamps after result
knowledge for a trade claim; this diagnostic makes no live decision.

Hourly closing bid/ask values can be from different instants; zero latency,
fees, depth, settlement revisions, collateral and execution uncertainty are
not represented. The pass is adaptive, not held out or significance corrected.
Apparent crossings are candidates for synchronized order-book validation, not
verified arbitrage, profitability, or trade recommendations. No orders.

Adaptive follow-up after observing results: fetch one-minute candles for the top
ten ranked apparent hourly crossings and their two legs, then compare at matched
minute-end timestamps with positive volume and valid quotes. Count matched
minutes and apparent crossings. Minute quotes remain potentially asynchronous;
no fill, cost, liquidity, significance, arbitrage or profit claim is permitted.

Adaptive live follow-up after observing historical crossings: request one page
of currently open KXCPI markets, choose the event with the most parsed threshold
contracts (event ticker lexicographic tie-break), and fetch each order book once
sequentially with request/receipt timestamps. Record best YES bids and best YES
asks derived from NO bids, displayed sizes, all nested pair crossings, and page
truncation. No orders. Snapshot legs are asynchronous, may move before use, and
no fees, depth walk, queue, capital, or fill assumptions are included. A crossing
is not a verified arbitrage or an execution recommendation.
