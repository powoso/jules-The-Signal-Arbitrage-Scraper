import requests
from plyer import notification
from textblob import TextBlob
import feedparser
import urllib.parse
import json
import time
import sys

def get_news_sentiment(keyword):
    """
    Parses Google News RSS for the keyword and calculates an average
    sentiment percentage (0-100) using TextBlob polarity.
    """
    encoded_keyword = urllib.parse.quote(keyword)
    url = f"https://news.google.com/rss/search?q={encoded_keyword}&hl=en-US&gl=US&ceid=US:en"

    try:
        feed = feedparser.parse(url)
        sentiments = []

        for entry in feed.entries[:20]: # Check top 20 news
            blob = TextBlob(entry.title)
            # TextBlob polarity ranges from -1.0 to 1.0. Convert to 0-100%
            sentiment = (blob.sentiment.polarity + 1) / 2 * 100
            sentiments.append(sentiment)

        if not sentiments:
            return 50, 0 # Default neutral, 0 volume

        avg_sentiment = sum(sentiments) / len(sentiments)
        return avg_sentiment, len(sentiments)
    except Exception as e:
        print(f"Error fetching news sentiment: {e}", file=sys.stderr)
        return 50, 0


def get_twitter_sentiment(keyword):
    """
    Parses Nitter instance RSS feeds for the keyword and calculates
    an average sentiment. Falls back to neutral 50% if Nitter instances fail.
    """
    # Try multiple nitter instances as they frequently go down
    instances = [
        "https://nitter.net",
        "https://nitter.cz",
        "https://nitter.poast.org"
    ]

    encoded_keyword = urllib.parse.quote(keyword)
    sentiments = []

    for instance in instances:
        url = f"{instance}/search/rss?f=tweets&q={encoded_keyword}"
        try:
            feed = feedparser.parse(url)
            if feed.entries:
                for entry in feed.entries[:20]:
                    # Nitter title usually contains the tweet text
                    blob = TextBlob(entry.title)
                    # TextBlob polarity ranges from -1.0 to 1.0. Convert to 0-100%
                    sentiment = (blob.sentiment.polarity + 1) / 2 * 100
                    sentiments.append(sentiment)
                break # Success on this instance
        except Exception:
            continue

    if not sentiments:
        print("Could not fetch Twitter/X data. Defaulting to neutral sentiment.", file=sys.stderr)
        return 50, 0 # Default neutral, 0 volume

    avg_sentiment = sum(sentiments) / len(sentiments)
    return avg_sentiment, len(sentiments)


def get_polymarket_prices(keyword):
    """
    Calls Polymarket's gamma API to find markets matching the keyword.
    Extracts the percentage chance of a 'Yes' resolution.
    Returns a dictionary with 'title' and 'yes_price' (0-100) or None if no match.
    """
    encoded_keyword = urllib.parse.quote(keyword)
    url = f"https://gamma-api.polymarket.com/events?query={encoded_keyword}&active=true&closed=false"

    try:
        response = requests.get(url, timeout=10)
        events = response.json()

        if not events:
            return None

        for event in events:
            for market in event.get('markets', []):
                try:
                    # outcomePrices is usually a string representation of a list like "[\"0.41\", \"0.59\"]"
                    prices = json.loads(market.get('outcomePrices', '[]'))
                    outcomes = json.loads(market.get('outcomes', '[]'))

                    # Look for "Yes"
                    for i, outcome in enumerate(outcomes):
                        if outcome.lower() == 'yes' and i < len(prices):
                            yes_price = float(prices[i])
                            return {
                                'title': market.get('question', event.get('title', '')),
                                'yes_price': yes_price * 100 # Convert to percentage (0-100)
                            }
                except Exception:
                    continue
    except Exception as e:
        print(f"Error fetching Polymarket data: {e}", file=sys.stderr)

    return None


def check_signals_and_notify(keyword):
    """
    Checks if the 'Yes' price is < 40% and sentiment signal > 70%.
    If true, triggers a desktop notification.
    """
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Monitoring keyword: '{keyword}'...")

    market_data = get_polymarket_prices(keyword)
    if not market_data:
        print("No active matching markets found on Polymarket.")
        return

    yes_price = market_data['yes_price']
    title = market_data['title']

    news_sentiment, news_volume = get_news_sentiment(keyword)
    twitter_sentiment, twitter_volume = get_twitter_sentiment(keyword)

    total_volume = news_volume + twitter_volume
    # Weighted average if there's volume, otherwise simple average
    if total_volume > 0:
        avg_sentiment = (news_sentiment * news_volume + twitter_sentiment * twitter_volume) / total_volume
    else:
        avg_sentiment = (news_sentiment + twitter_sentiment) / 2

    print(f"Market: {title}")
    print(f"'Yes' Price: {yes_price:.2f}%")
    print(f"Combined Sentiment: {avg_sentiment:.2f}% (News: {news_sentiment:.2f}%, Twitter/X: {twitter_sentiment:.2f}%)")
    print(f"Total Signal Volume: {total_volume} items (News: {news_volume}, Twitter/X: {twitter_volume})")

    # Check alert condition: 'Yes' price < 40% and sentiment > 70%
    if yes_price < 40 and avg_sentiment > 70:
        alert_title = "Market Signal Alert!"
        alert_message = (
            f"Keyword: {keyword}\n"
            f"'Yes' Price: {yes_price:.2f}%\n"
            f"Sentiment: {avg_sentiment:.2f}% | Volume: {total_volume}\n"
            f"Market: {title}"
        )
        print("--> ALERT CONDITION MET! Sending notification...")
        try:
            notification.notify(
                title=alert_title,
                message=alert_message,
                app_name='Market Monitor',
                timeout=10
            )
        except Exception as e:
            print(f"Failed to send notification: {e}")
    else:
        print("--> Conditions not met. No alert sent.")


if __name__ == "__main__":
    target_keyword = "Federal Reserve Interest Rates"

    # Check if a custom keyword was provided via command line
    if len(sys.argv) > 1:
        target_keyword = " ".join(sys.argv[1:])

    print(f"Starting continuous monitoring for '{target_keyword}'...")
    print("Press Ctrl+C to stop.\n")

    try:
        while True:
            check_signals_and_notify(target_keyword)
            print("---------------------------------------------------")
            # Wait 5 minutes before checking again
            time.sleep(300)
    except KeyboardInterrupt:
        print("\nMonitoring stopped by user. Exiting.")
        sys.exit(0)
