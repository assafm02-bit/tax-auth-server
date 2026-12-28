import os
import requests
from bs4 import BeautifulSoup
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

app = FastAPI()

API_KEY = os.getenv("API_KEY", "3gwOyCtU4WT0w8M_AUZJ3mViyqyYmWWY-YQtOvDX_lg")
TAX_URL = "https://taxinfo.taxes.gov.il/gmishurim/frmInputMekabel.aspx?cur=0"

class CompanyRequest(BaseModel):
    companyNo: str

@app.get("/")
def health_check():
    return {"status": "ok"}

@app.post("/tax-auth/withholding")
def check_tax_auth(req: CompanyRequest, x_api_key: str = Header(default="")):
    if API_KEY and x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="Invalid API Key")

    company_no = req.companyNo.strip()
    if not company_no:
        raise HTTPException(status_code=400, detail="Missing companyNo")

    session = requests.Session()
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    try:
        r_get = session.get(TAX_URL, headers=headers, timeout=15)
        r_get.raise_for_status()
        soup = BeautifulSoup(r_get.text, "html.parser")

        payload = {}
        for inp in soup.find_all("input", type="hidden"):
            name = inp.get("name")
            if name:
                payload[name] = inp.get("value", "")

        input_field = soup.find("input", {"type": "text"})
        if not input_field or not input_field.get("name"):
            title = soup.title.string.strip() if soup.title and soup.title.string else "ללא כותרת"
            snippet = soup.get_text(" ", strip=True)[:120]
            return {"withholding": title, "books": snippet}

        payload[input_field["name"]] = company_no
        submit_btn = soup.find("input", {"type": "submit"})
        if submit_btn and submit_btn.get("name"):
            payload[submit_btn["name"]] = submit_btn.get("value", "המשך")

        r_post = session.post(TAX_URL, data=payload, headers=headers, timeout=15)
        r_post.raise_for_status()
        text = r_post.text

        if "אימות" in text or "captcha" in text.lower():
            return {"withholding": "נדרש אימות/חסימה", "books": "נדרש אימות/חסימה"}

        res_soup = BeautifulSoup(text, "html.parser")
        page_text = res_soup.get_text(" ", strip=True)

        return {
            "withholding": "נבדק (ראה סטטוס)" if "ניכוי" in page_text else "לא נמצא אישור",
            "books": "נבדק" if "ניהול ספרים" in page_text else "לא נמצא"
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
