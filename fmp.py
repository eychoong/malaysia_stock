# zzMbY771q3b4KgEgZlLBcA7tX5CH3Rr5
import requests
import pandas as pd
# Conceptual example using Financial Modeling Prep for true global revenue estimates
fmp_url = f"https://financialmodelingprep.com/api/v3/analyst-estimates/1155.KL?apikey=zzMbY771q3b4KgEgZlLBcA7tX5CH3Rr5"
fmp_data = requests.get(fmp_url).json()
print(fmp_data)
# FMP outputs:
# [ { "date": "2025-12-31", "estimatedRevenueLow": ..., "estimatedRevenueAvg": ... } ]