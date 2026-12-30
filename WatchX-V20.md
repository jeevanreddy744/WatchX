# WatchX · Plate reading audit

Compare manually labelled vehicles with candidate readings. Use one row per vehicle to avoid counting the same track twice.

## Try the V20 review tool

Download [WatchX-V20-Review.html](WatchX-V20-Review.html) and open it locally in a browser. This standalone companion works separately from the original application. It reads only what you paste into its input box.

1. Inspect the synthetic example. **Exact precision** should be **33.33%**.
2. Replace the example with your own anonymised inputs in the displayed format and select **Calculate**.
3. Check the summary before exporting JSON. Changing the input invalidates the previous result.

## Reproduce the browser checks

From this directory, with Python 3.12 installed, run the following commands.

~~~sh
python -m pip install playwright
python -m playwright install chromium
python check_watchx_review.py
~~~

The test covers the example and a second calculation, mobile width, JSON downloads, invalid input and reset. It does not run the original app or validate its real-world accuracy.
