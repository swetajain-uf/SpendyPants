# 💸 SpendyPants — Expense Tracker
*"Your money's wearing the pants now"*

## Setup & Run

### 1. Install dependencies
```bash
pip install flask pandas pdfplumber openpyxl
```

### 2. Run the app
```bash
cd spendypants
python app.py
```

### 3. Open in browser
Go to: **http://localhost:5050**

---

## Features
- 📂 Upload PDF bank statements & Excel/CSV files
- 📋 Paste transactions directly (format: `MM/DD/YYYY Description Amount`)
- ✏️ Add transactions manually
- 🤖 Auto-categorization with best-guess classification
- ✏️ Click any category badge to reassign it
- 🥧 Pie chart breakdown by category (rent excluded)
- 📈 Month-over-month comparison — click category chips to select which to compare
- 💾 Persistent local storage (JSON file on your machine)
- 🗓️ Filter by month using the dropdown

## Default Categories
Food & Dining, Groceries, Transportation, Beauty & Personal Care,
Shopping, Entertainment, Rent/Housing, Subscriptions, Health & Wellness,
Travel, Utilities, Other

## Supported File Formats
- **PDF**: Bank/credit card statements (auto-detects date + description + amount rows)
- **Excel** (.xlsx, .xls): Looks for date, description, and amount/debit columns automatically
- **CSV**: Same as Excel

## Paste Format
```
01/15/2025  Starbucks Coffee        6.50
01/16/2025  Uber                   14.20
01/17/2025  Whole Foods Market     87.43
```
