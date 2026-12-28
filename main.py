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
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        )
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

        input_field = None
        for inp in soup.find_all("input"):
            inp_type = (inp.get("type") or "text").lower()
            inp_name = inp.get("name") or inp.get("id")
            if inp_name and inp_type not in (
                "hidden",
                "submit",
                "button",
                "checkbox",
                "radio",
                "image",
            ):
                input_field = inp
                break

        if not input_field:
            inputs_info = [
                f"{i.get('name')}:{i.get('type')}"
                for i in soup.find_all("input")
                if i.get("type") != "hidden"
            ]
            return {
                "withholding": "אין שדות קלט",
                "books": str(inputs_info)[:150],
            }

        field_key = input_field.get("name") or input_field.get("id")
        payload[field_key] = company_no
        submit_btn = soup.find("input", {"type": "submit"})
        if submit_btn and submit_btn.get("name"):
            payload[submit_btn["name"]] = submit_btn.get("value", "המשך")

        r_post = session.post(TAX_URL, data=payload, headers=headers, timeout=15)
        r_post.raise_for_status()
        text = r_post.text

        res_soup = BeautifulSoup(text, "html.parser")
        rows = res_soup.find_all("tr")

        target_row = None
        for tr in rows:
            cells = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
            if len(cells) >= 2 and any(company_no in c.replace("-", "") for c in cells):
                target_row = cells
                break

        if target_row:
            row_text = " ".join(target_row)

            if "לא קיים" in row_text or "לא נפתחו תיקים" in row_text:
                return {"withholding": 'תיק מ"ה לא קיים', "books": 'תיק מ"ה לא קיים'}

            if "תקנות" in row_text and len(target_row) < 10:
                books_str = target_row[-1] if target_row[-1] else "אין אישור"
                return {"withholding": 'עפ"י תקנות מ"ה*', "books": books_str}

            books_str = target_row[-1] if target_row[-1] else "לא צוין"
            withholding_validity = target_row[-2] if len(target_row) >= 6 else ""
            services_status = target_row[4] if len(target_row) > 4 else ""
            withholding_str = (
                f"{services_status} ({withholding_validity})".strip()
                if withholding_validity
                else (services_status or "נמצא - ראה אתר")
            )
            return {"withholding": withholding_str, "books": books_str}

        # אם לא נמצאה שורת טבלה - מחזיר אבחון מדויק של ה-URL, השדה והשדות שחזרו
        inputs_after = [
            i.get("name")
            for i in res_soup.find_all("input")
            if i.get("type") != "hidden"
        ][:10]
        return {
            "withholding": f"URL: {r_post.url} | field: {field_key} | tr: {len(rows)}",
            "books": f"inputs: {inputs_after}",
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)[:200])
