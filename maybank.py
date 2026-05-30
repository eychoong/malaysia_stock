# import yfinance as yf

# ticker = yf.Ticker("1155.KL")
# # This often contains the quarterly earnings breakdown
# # print(ticker.earnings_dates)
# print(ticker.get_earnings(as_dict=False, freq='yearly'))

import yfinance as yf
import pandas as pd

# 1. Initialize the ticker for Maybank (Bursa Malaysia)
ticker_symbol = "1155.KL"
maybank = yf.Ticker(ticker_symbol)

print(f"--- Fetching Data for Maybank ({ticker_symbol}) ---\n")

# 2. Get Historical EPS Estimates, Actuals, and Surprises
# This returns a DataFrame indexed by the earnings date
try:
    eps_history = maybank.earnings_history
    if eps_history is not None and not eps_history.empty:
        print("✅ Successfully retrieved EPS history:")
        # Displaying key columns: epsEstimate, epsActual, epsDifference, surprisePercent
        print(eps_history[['epsEstimate', 'epsActual', 'epsDifference', 'surprisePercent']].head(6))
    else:
        print("❌ No historical EPS data returned by yfinance for this ticker.")
except Exception as e:
    print(f"Error fetching EPS history: {e}")

print("\n" + "="*50 + "\n")

# 3. Get Upcoming/Current Revenue Estimates
try:
    rev_estimates = maybank.revenue_estimate
    if rev_estimates is not None and not rev_estimates.empty:
        print("✅ Successfully retrieved Revenue Estimates:")
        print(rev_estimates)
    else:
        print("❌ No Revenue estimate data returned by yfinance for this ticker.")
except Exception as e:
    print(f"Error fetching Revenue estimates: {e}")


