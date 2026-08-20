from mcp.server.fastmcp import FastMCP
from playwright.async_api import TimeoutError as PlaywrightTimeout
from playwright.async_api import async_playwright

mcp = FastMCP("weather-Israel")

FORECAST_URL = "https://www.weather2day.co.il/forecast"

_playwright = None
_browser    = None
_page       = None


@mcp.tool()
async def open_weather_forecast_israel() -> str:
    """
    פותח דפדפן Chromium ומנווט לאתר מזג האויר הישראלי.
    יש לקרוא לפונקציה זו ראשונה לפני כל פעולה אחרת.
    """
    global _playwright, _browser, _page

    if _browser is not None:
        await _browser.close()
        await _playwright.stop()

    _playwright = await async_playwright().start()
    _browser = await _playwright.chromium.launch(headless=False, slow_mo=100)
    _page = await _browser.new_page()

    # networkidle – מחכה שגם ה-JavaScript של הדף יסיים לרוץ
    await _page.goto(FORECAST_URL, wait_until="networkidle")

    return f"✅ הדפדפן נפתח בהצלחה ועבר לכתובת: {FORECAST_URL}"


@mcp.tool()
async def enter_weather_forecast_city_israel(city: str) -> str:
    """
    מזין שם עיר בשדה החיפוש שבדף מזג האויר.
    יש לקרוא לפונקציה open_weather_forecast_israel לפני שימוש בפונקציה זו.

    Args:
        city: שם העיר לחיפוש (לדוגמה: 'תל אביב', 'ירושלים')
    """
    global _page

    if _page is None:
        return "❌ שגיאה: הדפדפן לא פתוח. קרא תחילה ל-open_weather_forecast_israel."

    try:
        # מציאת שדה הקלט לפי ה-ID האמיתי מה-DevTools
        search_input = _page.locator("#city_search_forecast")
        await search_input.wait_for(state="visible", timeout=10_000)

        await search_input.click()
        await search_input.fill("")

        # הקלדה תו-תו כדי להפעיל את ה-autocomplete
        await search_input.type(city, delay=100)

        # המתנה לטעינת רשימת ההצעות
        await _page.wait_for_timeout(1_500)

        return f"✅ העיר '{city}' הוזנה בהצלחה בשדה החיפוש."

    except PlaywrightTimeout:
        return "❌ שגיאת טיימאוט: שדה החיפוש לא נמצא תוך 10 שניות."
    except Exception as e:
        return f"❌ שגיאה בעת הזנת העיר: {e}"


@mcp.tool()
async def select_weather_forecast_city_israel() -> str:
    """
    בוחרת את הפריט הראשון ברשימת הערים שהופיעה לאחר ההקלדה.
    יש לקרוא תחילה ל-enter_weather_forecast_city_israel.
    """
    global _page

    if _page is None:
        return "❌ שגיאה: הדפדפן לא פתוח."

    try:
        # מה-DevTools רואים: הפריטים הם <div> ישירים בתוך autocomplete-list
        # כל div מכיל: טקסט + <input type="hidden" value="שם העיר">
        first_suggestion = _page.locator(
            "#city_search_forecastautocomplete-list > div"
        ).first

        await first_suggestion.wait_for(state="visible", timeout=10_000)

        # שליפת שם העיר מה-input hidden שבתוך ה-div
        city_text = await first_suggestion.locator("input[type='hidden']").get_attribute("value")

        # לחיצה על הפריט הראשון
        await first_suggestion.click()

        # המתנה לטעינת דף התחזית
        await _page.wait_for_load_state("networkidle", timeout=15_000)

        return f"✅ נבחרה העיר: '{city_text}'. דף התחזית נטען בהצלחה."

    except PlaywrightTimeout:
        return "❌ שגיאת טיימאוט: רשימת הערים לא הופיעה תוך 10 שניות."
    except Exception as e:
        return f"❌ שגיאה בעת בחירת העיר: {e}"
    
@mcp.tool()
async def get_forecast_content_israel() -> str:
    """
    מחלצת את תוכן התחזית מהדף הטעון לאחר בחירת עיר.
    יש לקרוא לפונקציה זו רק לאחר בחירת העיר ב-select_weather_forecast_city_israel.
    """
    global _page

    if _page is None:
        return "❌ שגיאה: הדפדפן לא פתוח."

    try:
        # אנו נתמקד באזור התחזית העיקרי (לרוב יש אלמנט שמכיל את הטבלה או המידע)
        # נבצע ניקוי של תגיות HTML מיותרות ונשאיר רק טקסט נקי
        forecast_container = _page.locator("body") # ניתן לצמצם ל-selector ספציפי אם ידוע
        
        # המתנה קצרה לוודא שהתוכן התרנדר
        await _page.wait_for_timeout(1000)
        
        # שליפת הטקסט הנקי מכל הדף (או מאזור ספציפי)
        content = await forecast_container.inner_text()
        
        # ניקוי בסיסי: מחיקת שורות ריקות מרובות
        cleaned_content = "\n".join([line.strip() for line in content.splitlines() if line.strip()])
        
        return f"תוכן התחזית שנשלף:\n\n{cleaned_content[:4000]}" # הגבלה ל-4000 תווים כדי לא להעמיס על ה-Token window

    except Exception as e:
        return f"❌ שגיאה בחילוץ התוכן: {e}"


def main():
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
