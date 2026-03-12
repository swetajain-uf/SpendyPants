from flask import Flask, render_template, request, jsonify
import json
import os
import re
import pdfplumber
import pandas as pd
from datetime import datetime
import uuid
import urllib.request

app = Flask(__name__)
app.config['UPLOAD_FOLDER'] = os.path.join(os.path.dirname(__file__), 'uploads')
DATA_FILE = os.path.join(os.path.dirname(__file__), 'transactions.json')

CATEGORIES = [
    "Food & Dining", "Groceries", "Transportation", "Beauty & Personal Care",
    "Shopping", "Entertainment", "Rent/Housing", "Subscriptions",
    "Health & Wellness", "Travel", "Utilities", "Other"
]

OPENAI_API_URL = "https://api.openai.com/v1/chat/completions"
OPENAI_MODEL   = "gpt-4o-mini"   # fast + cheap; change to "gpt-4o" for higher quality

def get_api_key():
    return os.environ.get("OPENAI_API_KEY", "")

def call_llm(system_prompt, user_prompt, max_tokens=1024):
    """Call OpenAI chat completions endpoint."""
    api_key = get_api_key()
    if not api_key:
        return None
    payload = json.dumps({
        "model": OPENAI_MODEL,
        "max_tokens": max_tokens,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user",   "content": user_prompt}
        ]
    }).encode("utf-8")
    req = urllib.request.Request(
        OPENAI_API_URL, data=payload,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read())
            return data["choices"][0]["message"]["content"]
    except Exception as e:
        print(f"OpenAI API error: {e}")
        return None

def llm_categorize_batch(pairs):
    """pairs: list of (description, hint_category). Returns list of category strings or None."""
    lines = []
    for i, (desc, hint) in enumerate(pairs):
        hint_str = f" [statement category: {hint}]" if hint and hint.strip() else ""
        lines.append(f"{i+1}. {desc}{hint_str}")
    system = f"""You are a financial transaction categorizer. Assign each transaction to exactly one category from this list:
{', '.join(CATEGORIES)}

- Use the [statement category] hint if provided as a strong signal
- Reply ONLY with a valid JSON array of strings, one per transaction, in order
- Example for 3 transactions: ["Food & Dining", "Groceries", "Transportation"]
- No explanation, no markdown fences — just the JSON array"""
    result = call_llm(system, "Categorize:\n" + "\n".join(lines), max_tokens=600)
    if result:
        try:
            match = re.search(r'\[.*?\]', result, re.DOTALL)
            if match:
                cats = json.loads(match.group())
                if len(cats) == len(pairs):
                    return [c if c in CATEGORIES else "Other" for c in cats]
        except:
            pass
    return None

# Fallback keyword categorizer
CATEGORY_KEYWORDS = {
    "Rent/Housing": ["rent", "mortgage", "hoa", "apartment", "lease"],
    "Groceries": ["walmart", "kroger", "safeway", "whole foods", "trader joe", "aldi", "publix", "costco", "food lion", "sprouts", "wegmans", "heb", "meijer", "grocery"],
    "Food & Dining": ["restaurant", "cafe", "coffee", "starbucks", "mcdonald", "chipotle", "subway", "pizza", "burger", "doordash", "uber eats", "grubhub", "dining", "diner", "grill", "sushi", "taco", "wendy", "chick-fil", "dunkin", "panera", "domino", "papa john", "sweetgreen"],
    "Transportation": ["uber", "lyft", "taxi", "metro", "transit", "parking", "shell", "bp", "chevron", "exxon", "mobil", "amtrak", "toll", "e-zpass", "mta", "cta", "zipcar"],
    "Beauty & Personal Care": ["salon", "spa", "ulta", "sephora", "nail", "haircut", "barber", "beauty", "cosmetic", "skincare", "massage"],
    "Shopping": ["amazon", "ebay", "etsy", "h&m", "zara", "gap", "old navy", "nordstrom", "macy", "tj maxx", "marshalls", "target", "nike", "adidas", "best buy", "home depot", "ikea", "wayfair"],
    "Entertainment": ["netflix", "hulu", "spotify", "apple music", "disney", "hbo", "peacock", "cinema", "movie", "theater", "concert", "ticketmaster", "steam", "xbox", "playstation", "nintendo", "amc"],
    "Subscriptions": ["subscription", "monthly", "membership", "annual", "renewal"],
    "Health & Wellness": ["pharmacy", "cvs", "walgreens", "rite aid", "doctor", "hospital", "clinic", "dental", "vision", "gym", "planet fitness", "equinox", "insurance", "copay", "prescription"],
    "Travel": ["hotel", "airbnb", "marriott", "hilton", "hyatt", "expedia", "booking.com", "vrbo", "resort", "motel"],
    "Utilities": ["electric", "water", "internet", "comcast", "verizon", "at&t", "t-mobile", "spectrum", "cox", "pge", "con ed"],
}

def keyword_categorize(desc):
    d = desc.lower()
    for cat, kws in CATEGORY_KEYWORDS.items():
        if any(k in d for k in kws):
            return cat
    return "Other"

def categorize_items(items):
    """items: list of dicts with 'description' and optional 'hint_category'."""
    pairs = [(it.get('description',''), it.get('hint_category','')) for it in items]
    if get_api_key():
        results = []
        for i in range(0, len(pairs), 25):
            batch = pairs[i:i+25]
            cats = llm_categorize_batch(batch)
            results.extend(cats if cats else [keyword_categorize(p[0]) for p in batch])
        return results
    return [keyword_categorize(p[0]) for p in pairs]

# ─── Data helpers ─────────────────────────────────────────────────────────────
def load_transactions():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, 'r') as f:
            return json.load(f)
    return []

def save_transactions(txns):
    with open(DATA_FILE, 'w') as f:
        json.dump(txns, f, indent=2)

def parse_amount(val):
    if val is None: return None
    s = str(val).replace(',','').replace('$','').strip()
    if s.startswith('(') and s.endswith(')'): s = '-' + s[1:-1]
    try: return float(s)
    except: return None

def parse_date(val):
    if val is None: return None
    if isinstance(val, datetime): return val.strftime('%Y-%m-%d')
    s = str(val).strip()
    for fmt in ['%m/%d/%Y','%m/%d/%y','%Y-%m-%d','%m-%d-%Y','%b %d, %Y','%B %d, %Y','%d/%m/%Y','%b. %d, %Y','%b %d %Y']:
        try: return datetime.strptime(s, fmt).strftime('%Y-%m-%d')
        except: continue
    return None

# ─── PDF extraction (improved) ────────────────────────────────────────────────
IGNORE_RE = re.compile(
    r'(total|balance|subtotal|payment due|thank you|account number|statement|'
    r'page \d+|interest charge|minimum due|credit limit|available credit|'
    r'opening balance|closing balance|previous balance|new balance|summary|'
    r'^\s*date\s+desc|^\s*trans\s+date)', re.IGNORECASE)

AMOUNT_RE = re.compile(r'^\$?[\-\(]?\d{1,6}[,\d]*\.\d{2}\)?$')

def extract_from_pdf(filepath):
    items = []
    seen = set()
    fname = os.path.basename(filepath)

    # Patterns for line-based extraction
    pats = [
        re.compile(r'^(\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4})\s+(.{3,70}?)\s+\$?([\-\(]?\d{1,6}[,\d]*\.\d{2}\)?)$'),
        re.compile(r'(\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4})\s+(.+?)\s+\$?([\-\(]?\d{1,6}[,\d]*\.\d{2}\)?)$'),
        re.compile(r'^([A-Za-z]{3,9}\.?\s+\d{1,2},?\s*\d{4})\s+(.{3,70}?)\s+\$?([\-\(]?\d{1,6}[,\d]*\.\d{2}\)?)$'),
    ]

    with pdfplumber.open(filepath) as pdf:
        for page in pdf.pages:
            # Try table extraction first
            tables = page.extract_tables()
            for table in tables:
                for row in table:
                    if not row or len(row) < 2: continue
                    row = [str(c).strip() if c else '' for c in row]
                    date_str = amt = desc = hint = None
                    for cell in row:
                        if not date_str and re.match(r'\d{1,2}[\/\-]\d{1,2}', cell):
                            date_str = parse_date(cell)
                        elif not amt and AMOUNT_RE.match(cell.replace(' ','')):
                            v = parse_amount(cell)
                            if v and v > 0: amt = v
                    non_num = [c for c in row if c and not AMOUNT_RE.match(c.replace(',','').replace('$','')) and not re.match(r'^\d{1,2}[\/\-]', c)]
                    if non_num: desc = max(non_num, key=len)
                    cat_cells = [c for c in row if any(k in c.lower() for k in ['dining','grocery','transport','travel','shop','entertain','health','utility','beauty','personal'])]
                    if cat_cells: hint = cat_cells[0]
                    key = (date_str, desc, amt)
                    if date_str and desc and amt and key not in seen and desc and not IGNORE_RE.search(desc):
                        seen.add(key)
                        items.append({'description': desc, 'hint_category': hint or '', 'date': date_str, 'amount': amt, 'account': fname})

            # Line-by-line fallback
            text = page.extract_text()
            if not text: continue
            for line in text.split('\n'):
                line = line.strip()
                if len(line) < 8 or IGNORE_RE.search(line): continue
                for pat in pats:
                    m = pat.match(line)
                    if m:
                        date_str = parse_date(m.group(1))
                        desc = m.group(2).strip()
                        amt = parse_amount(m.group(3))
                        if date_str and desc and amt and amt > 0 and len(desc) > 2:
                            key = (date_str, desc, amt)
                            if key not in seen and not IGNORE_RE.search(desc):
                                seen.add(key)
                                items.append({'description': desc, 'hint_category': '', 'date': date_str, 'amount': amt, 'account': fname})
                        break

    if not items: return []
    cats = categorize_items(items)
    return [{'id': str(uuid.uuid4()), 'date': it['date'], 'description': it['description'],
              'amount': it['amount'], 'category': cat, 'account': it['account']}
             for it, cat in zip(items, cats)]

def extract_from_excel(filepath):
    items = []
    xl = pd.ExcelFile(filepath)
    for sheet in xl.sheet_names:
        df = xl.parse(sheet)
        df.columns = [str(c).lower().strip() for c in df.columns]
        date_col = next((c for c in df.columns if any(k in c for k in ['date','posted','trans'])), None)
        desc_col = next((c for c in df.columns if any(k in c for k in ['desc','merchant','payee','name','memo','detail'])), None)
        amt_col  = next((c for c in df.columns if any(k in c for k in ['amount','debit','charge','withdrawal'])), None)
        cat_col  = next((c for c in df.columns if any(k in c for k in ['category','cat','type','label'])), None)
        if not (date_col and desc_col and amt_col): continue
        for _, row in df.iterrows():
            date_str = parse_date(row.get(date_col))
            desc = str(row.get(desc_col,'')).strip()
            amt  = parse_amount(row.get(amt_col))
            hint = str(row.get(cat_col,'')).strip() if cat_col else ''
            if date_str and desc and amt and amt > 0 and desc.lower() not in ['nan','']:
                items.append({'description': desc, 'hint_category': hint, 'date': date_str, 'amount': amt, 'account': os.path.basename(filepath)})
    if not items: return []
    cats = categorize_items(items)
    return [{'id': str(uuid.uuid4()), 'date': it['date'], 'description': it['description'],
              'amount': it['amount'], 'category': cat, 'account': it['account']}
             for it, cat in zip(items, cats)]

def parse_pasted_text(text):
    items = []
    pats = [
        re.compile(r'^(\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4})\s+(.+?)\s+\$?([\-\(]?\d[\d,]*\.?\d{0,2}\)?)$'),
        re.compile(r'^(\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4})\t(.+)\t\$?([\d,]+\.?\d{0,2})'),
    ]
    for line in text.split('\n'):
        line = line.strip()
        if len(line) < 6: continue
        for pat in pats:
            m = pat.match(line)
            if m:
                date_str = parse_date(m.group(1))
                desc = m.group(2).strip()
                amt  = parse_amount(m.group(3))
                if date_str and desc and amt and amt > 0:
                    items.append({'description': desc, 'hint_category': '', 'date': date_str, 'amount': amt, 'account': 'Pasted'})
                break
    if not items: return []
    cats = categorize_items(items)
    return [{'id': str(uuid.uuid4()), 'date': it['date'], 'description': it['description'],
              'amount': it['amount'], 'category': cat, 'account': 'Pasted'}
             for it, cat in zip(items, cats)]

def build_spending_summary(txns):
    if not txns: return "No transactions loaded yet."
    monthly, cat_totals = {}, {}
    for t in txns:
        m = t['date'][:7]
        monthly[m] = monthly.get(m,0) + t['amount']
        cat_totals[t['category']] = cat_totals.get(t['category'],0) + t['amount']
    lines = ["Monthly totals (recent first):"]
    for m in sorted(monthly.keys(), reverse=True)[:6]:
        lines.append(f"  {m}: ${monthly[m]:.2f}")
    lines.append("\nAll-time category totals:")
    for cat, amt in sorted(cat_totals.items(), key=lambda x:-x[1]):
        lines.append(f"  {cat}: ${amt:.2f}")
    lines.append(f"\nTotal transactions: {len(txns)}, date range: {min(t['date'] for t in txns)} → {max(t['date'] for t in txns)}")
    return "\n".join(lines)

# ─── Routes ──────────────────────────────────────────────────────────────────
@app.route('/')
def index():
    return render_template('index.html', categories=CATEGORIES, api_key_set=bool(get_api_key()))

@app.route('/api/transactions')
def get_transactions():
    month = request.args.get('month')
    txns = load_transactions()
    if month: txns = [t for t in txns if t['date'].startswith(month)]
    return jsonify(txns)

@app.route('/api/months')
def get_months():
    txns = load_transactions()
    return jsonify(sorted(set(t['date'][:7] for t in txns), reverse=True))

@app.route('/api/upload', methods=['POST'])
def upload_file():
    if 'file' not in request.files: return jsonify({'error': 'No file'}), 400
    file = request.files['file']
    if not file.filename: return jsonify({'error': 'No file selected'}), 400
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], file.filename)
    file.save(filepath)
    try:
        fn = file.filename.lower()
        if fn.endswith('.pdf'):           new_txns = extract_from_pdf(filepath)
        elif fn.endswith(('.xlsx','.xls')): new_txns = extract_from_excel(filepath)
        elif fn.endswith('.csv'):
            df = pd.read_csv(filepath)
            xp = filepath + '.xlsx'; df.to_excel(xp, index=False)
            new_txns = extract_from_excel(xp)
        else: return jsonify({'error': 'Unsupported format'}), 400
        txns = load_transactions(); txns.extend(new_txns); save_transactions(txns)
        return jsonify({'imported': len(new_txns), 'transactions': new_txns})
    except Exception as e:
        import traceback; traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@app.route('/api/paste', methods=['POST'])
def paste_transactions():
    data = request.json or {}
    text = data.get('text','').strip()
    if not text: return jsonify({'imported': 0, 'transactions': []})
    new_txns = parse_pasted_text(text)
    if new_txns:
        txns = load_transactions(); txns.extend(new_txns); save_transactions(txns)
    return jsonify({'imported': len(new_txns), 'transactions': new_txns})

@app.route('/api/update_category', methods=['POST'])
def update_category():
    data = request.json
    txns = load_transactions()
    for t in txns:
        if t['id'] == data.get('id'): t['category'] = data.get('category'); break
    save_transactions(txns)
    return jsonify({'success': True})

@app.route('/api/delete', methods=['POST'])
def delete_transaction():
    data = request.json
    txns = [t for t in load_transactions() if t['id'] != data.get('id')]
    save_transactions(txns)
    return jsonify({'success': True})

@app.route('/api/add_manual', methods=['POST'])
def add_manual():
    data = request.json
    txn = {'id': str(uuid.uuid4()), 'date': data.get('date'), 'description': data.get('description'),
           'amount': float(data.get('amount',0)), 'category': data.get('category','Other'), 'account': data.get('account','Manual')}
    txns = load_transactions(); txns.append(txn); save_transactions(txns)
    return jsonify(txn)

@app.route('/api/chat', methods=['POST'])
def chat():
    if not get_api_key():
        return jsonify({'reply': '⚠️ Set the OPENAI_API_KEY environment variable to enable the AI assistant.\n\nIn your terminal before running the app:\nexport OPENAI_API_KEY=sk-...\npython3 app.py'})
    data = request.json or {}
    user_message = data.get('message','')
    history = data.get('history', [])
    summary = build_spending_summary(load_transactions())
    system = f"""You are SpendyPants AI 💸, a friendly, witty personal finance assistant.
You have the user's real spending data. Give specific, practical advice referencing their actual numbers.
Be concise (2-4 paragraphs), warm, and occasionally use light humor. Never be preachy.

USER'S SPENDING DATA:
{summary}"""
    messages = [{"role": "system", "content": system}] + history + [{"role": "user", "content": user_message}]
    payload = json.dumps({"model": OPENAI_MODEL, "max_tokens": 600, "messages": messages}).encode()
    req = urllib.request.Request(OPENAI_API_URL, data=payload,
        headers={"Authorization": f"Bearer {get_api_key()}", "Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return jsonify({'reply': json.loads(resp.read())["choices"][0]["message"]["content"]})
    except Exception as e:
        return jsonify({'reply': f'Connection error: {e}'})

@app.route('/api/insights')
def get_insights():
    if not get_api_key(): return jsonify({'insights': []})
    txns = load_transactions()
    if not txns: return jsonify({'insights': []})
    system = 'You are a financial advisor. Return ONLY a valid JSON array (no markdown) of 3-4 insight objects, each with keys: "emoji", "title", "body". Be specific, actionable, and reference actual numbers.'
    result = call_llm(system, f"Spending data:\n{build_spending_summary(txns)}", max_tokens=700)
    if result:
        try:
            match = re.search(r'\[.*\]', result, re.DOTALL)
            if match: return jsonify({'insights': json.loads(match.group())})
        except: pass
    return jsonify({'insights': []})

if __name__ == '__main__':
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    app.run(debug=True, port=5050)
