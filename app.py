import os
from flask import Flask, render_template, jsonify, request
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockSnapshotRequest
import requests
from datetime import datetime

app = Flask(__name__)

# ==========================================
# 1. API KEYS (CLOUD CONFIGURATION)
# ==========================================
# We fetch these from the Cloud Server's "Environment Variables"
API_KEY = os.environ.get("ALPACA_KEY")
SECRET_KEY = os.environ.get("ALPACA_SECRET")
FMP_KEY = os.environ.get("FMP_KEY")

# Initialize Alpaca
# (We add a check to prevent crashes if keys are missing during local tests)
if API_KEY and SECRET_KEY:
    stock_client = StockHistoricalDataClient(API_KEY, SECRET_KEY)
else:
    print("WARNING: API Keys not found. Set them in your Environment Variables.")
    stock_client = None

# ==========================================
# 2. HELPER FUNCTIONS
# ==========================================
def get_alpaca_news(topic, limit=5):
    """Asks Alpaca for news on a specific topic (Earnings, Fed, etc)"""
    try:
        url = "https://data.alpaca.markets/v1beta1/news"
        headers = {
            "APCA-API-KEY-ID": API_KEY,
            "APCA-API-SECRET-KEY": SECRET_KEY
        }
        params = {
            "limit": limit,
            "include_content": "false",
            "sort": "desc" 
        }
        
        if topic == "earnings":
            params["symbols"] = "SPY,QQQ,NVDA,TSLA,AAPL,AMD,MSFT,AMZN" 
        elif topic == "analyst":
            params["symbols"] = "NVDA,TSLA,AAPL,AMD,PLTR,COIN" 
        elif topic == "econ":
            params["symbols"] = "SPY,QQQ,IWM,VIXY"

        response = requests.get(url, headers=headers, params=params)
        data = response.json()
        
        articles = []
        for item in data.get('news', []):
            articles.append({
                'headline': item.get('headline', 'No Headline'),
                'source': item.get('source', 'Unknown'),
                'url': item.get('url', '#'),
                'symbols': item.get('symbols', [])
            })
        return articles
    except:
        return []

def fmp_screen(sort_criteria, limit=5):
    """Uses the Stock Screener (Modern Endpoint)"""
    try:
        url = f"https://financialmodelingprep.com/api/v3/stock-screener?priceMoreThan=5&limit={limit}&apikey={FMP_KEY}"
        response = requests.get(url)
        data = response.json()
        
        if isinstance(data, list):
            if sort_criteria == 'gainers':
                return sorted(data, key=lambda x: x.get('changesPercentage', 0), reverse=True)[:limit]
            elif sort_criteria == 'losers':
                return sorted(data, key=lambda x: x.get('changesPercentage', 0))[:limit]
            elif sort_criteria == 'volume':
                return sorted(data, key=lambda x: x.get('volume', 0), reverse=True)[:limit]
        return []
    except:
        return []

# ==========================================
# 3. ROUTES
# ==========================================
@app.route("/")
def home(): return render_template("home.html")

@app.route("/station")
def station(): return render_template("station.html")

@app.route("/sectors")
def sectors(): return render_template("sectors.html")

@app.route("/catalysts")
def catalysts(): return render_template("catalysts.html")

# ==========================================
# 4. API ENDPOINTS
# ==========================================

@app.route("/get_home_data")
def get_home_data():
    try:
        # 1. Market Mood (Alpaca)
        symbols = ["SPY", "QQQ", "DIA", "IWM", "VIXY"]
        snap = stock_client.get_stock_snapshot(StockSnapshotRequest(symbol_or_symbols=symbols))
        
        market_data = []
        vix_data = {'price': "N/A", 'change': 0}
        total_change = 0

        for sym in symbols:
            if sym not in snap: continue
            d = snap[sym]
            curr = d.latest_trade.price
            prev = d.previous_daily_bar.close
            pct = ((curr - prev) / prev) * 100
            
            if sym == "VIXY":
                vix_data = {'price': f"${curr:.2f}", 'change': f"{pct:.2f}"}
            else:
                total_change += pct
                market_data.append({'symbol': sym, 'percent': f"{pct:.2f}%", 'is_up': pct >= 0})

        # 2. Breadth (FMP Screener)
        gainers = fmp_screen('gainers')
        losers = fmp_screen('losers')
        actives = fmp_screen('volume')

        return jsonify({
            'mood': "BULLISH" if total_change > 0 else "BEARISH",
            'indices': market_data,
            'vix': vix_data,
            'gainers': gainers,
            'losers': losers,
            'actives': actives
        })

    except Exception as e:
        print(f"Home Error: {e}")
        return jsonify({'error': str(e)})

@app.route("/get_sectors")
def get_sectors():
    try:
        # Use Alpaca ETFs for Sector Data (Reliable)
        sector_map = {
            "XLK": "Technology", "XLF": "Financials", "XLV": "Health Care",
            "XLY": "Consumer Disc", "XLP": "Consumer Staples", "XLE": "Energy",
            "XLI": "Industrials", "XLB": "Materials", "XLU": "Utilities",
            "XLRE": "Real Estate", "XLC": "Comm Services"
        }
        
        symbols = list(sector_map.keys())
        snap = stock_client.get_stock_snapshot(StockSnapshotRequest(symbol_or_symbols=symbols))
        
        results = []
        for sym in symbols:
            d = snap[sym]
            curr = d.latest_trade.price
            prev = d.previous_daily_bar.close
            pct = ((curr - prev) / prev) * 100
            
            results.append({
                'sector': sector_map[sym],
                'changesPercentage': f"{pct:.2f}%",
                'raw_pct': pct
            })
            
        sorted_sec = sorted(results, key=lambda x: x['raw_pct'], reverse=True)
        return jsonify({'all': sorted_sec})
    except Exception as e:
        print(f"Sector Error: {e}")
        return jsonify({'all': []})

@app.route("/get_catalysts")
def get_catalysts():
    try:
        # Using Alpaca News Streams (No Legacy Errors)
        earnings_news = get_alpaca_news("earnings", limit=10)
        econ_news = get_alpaca_news("econ", limit=10)
        analyst_news = get_alpaca_news("analyst", limit=10)

        return jsonify({
            'earnings': earnings_news,
            'econ': econ_news,
            'upgrades': analyst_news
        })
        
    except Exception as e:
        print(f"Cat Error: {e}")
        return jsonify({'earnings': [], 'econ': [], 'upgrades': []})

@app.route("/get_stock", methods=["POST"])
def get_stock():
    try:
        user_request = request.get_json()
        symbol = user_request.get('symbol', 'SPY').upper()
        
        snapshot_req = StockSnapshotRequest(symbol_or_symbols=symbol)
        snapshot = stock_client.get_stock_snapshot(snapshot_req)
        data = snapshot[symbol]
        
        current_price = data.latest_trade.price
        prev_close = data.previous_daily_bar.close
        change = current_price - prev_close
        percent = (change / prev_close) * 100

        formatted_news = []
        try:
            url = f"https://data.alpaca.markets/v1beta1/news?symbols={symbol}&limit=5"
            headers = {"APCA-API-KEY-ID": API_KEY, "APCA-API-SECRET-KEY": SECRET_KEY}
            response = requests.get(url, headers=headers)
            news_data = response.json()
            articles = news_data.get('news', [])
            for article in articles:
                formatted_news.append({
                    'headline': article.get('headline', 'No Headline'),
                    'source': article.get('source', 'Unknown'),
                    'url': article.get('url', '#')
                })
        except: pass

        shares_txt = "N/A"
        try:
            fmp_url = f"https://financialmodelingprep.com/api/v3/profile/{symbol}?apikey={FMP_KEY}"
            fmp = requests.get(fmp_url, timeout=3).json()
            if isinstance(fmp, list) and len(fmp) > 0:
                shares_txt = f"{fmp[0].get('mktCap', 0):,}"
        except: pass

        return jsonify({
            'symbol': symbol, 
            'price': f"${current_price:.2f}", 
            'change': change,
            'percent': f"{percent:.2f}%",
            'high': f"${data.daily_bar.high:.2f}",
            'low': f"${data.daily_bar.low:.2f}",
            'open': f"${data.daily_bar.open:.2f}",
            'volume': f"{data.daily_bar.volume:,}",
            'shares': shares_txt, 
            'news': formatted_news,
            'error': None
        })
        
    except Exception as e:
        return jsonify({'error': "Data Unavailable"})

if __name__ == "__main__":
    app.run(debug=True)