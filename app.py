import streamlit as st
import pandas as pd
import re
from io import StringIO
from datetime import datetime

# =========================
# Column Synonyms Mapping
# =========================
COLUMN_SYNONYMS = {
    'Sales Order No.': ['reference', 'Reference', 'ref', 'Ref', 'Order', 'PO'],
    'Pick Date': ['pick date', 'Pick Date', 'date', 'Date', 'Order Date'],
    'Item No.': ['item', 'Item', 'sku', 'SKU', 'Item No.', 'Item Number'],
    'Each Qty': ['qty', 'Qty', 'quantity', 'Quantity', 'Each Qty'],
    'WHSE': ['whse', 'WHSE', 'warehouse', 'Warehouse'],
    'CLIENT': ['client', 'Client', 'Customer', 'customer id'],
    'Ship To': ['name', 'Name', 'Ship To', 'ship to', 'recipient', 'ship to name', 'Ship To Name', 'Ship to Name'],
    'Ship To Name 2': ['name 2', 'Name 2', 'ship to name 2', 'Ship To Name 2', 
                       'phone', 'Phone', 'phone #', 'phone number', 'Phone Number',
                       'phone no', 'Phone No', 'telephone', 'Telephone', 'tel',
                       'contact', 'Contact', 'attention', 'Attention'],
    'Street': ['street', 'Street', 'Address', 'address'],
    'City': ['city', 'City'],
    'state': ['province', 'Province', 'state', 'State'],
    'Zip Code': ['zip code', 'Zip Code', 'postal', 'Postal', 'ZIP'],
    'Country/Region': ['country', 'Country', 'Country/Region'],
    'Customer PO': ['customer po', 'Customer PO', 'PO', 'po number'],
    'Pro Number': ['pro', 'Pro', 'PRO', 'pro number', 'tracking', 'Tracking', 
                   'tracknumber', 'tracking #', 'tracking number', 'Tracking Number',
                   'track no', 'Track No', 'track_no', 'pro_no'],
    'Ship To Code': ['shiptocode', 'ShipToCode', 'ship to code', 'Ship To Code', 
                     'Ship Code', 'shipping code', 'Shipping Code', 'ship_code',
                     'shipto code', 'ShipTo', 'ship_to_code'],
    'SCAC': ['scac', 'SCAC', 'Scac', 'carrier code', 'Carrier Code', 'carrier_scac'],
    'Reference 1': ['reference 1', 'Reference 1', 'ref 1', 'Ref 1', 'ref1', 'REF1'],
    'Reference 2': ['reference 2', 'Reference 2', 'ref 2', 'Ref 2', 'ref2', 'REF2'],
    'Carrier': ['carrier', 'Carrier', 'carrier name', 'Carrier Name', 'carrier_name', 
                'Carrier_Name', 'carriername', 'Truck'],
}

# =========================
# Step 1: Force-Standardize Every Cell to Excel "General" Format
# =========================
def clean_cell_to_general(val):
    """
    Converts any Excel-copied cell (Number, Accounting, Currency, Custom, Text)
    into plain 'General' text before any parser touches it:
    - Converts non-breaking spaces (\xa0), zero-width spaces, BOM, and tabs/newlines to clean spaces
    - Strips ASCII control characters
    - Strips surrounding clipboard quotes Excel adds around formatted numbers (e.g., "1,008.00")
    - Converts formatted numbers like "1,008.00" or "1008.00" into clean "1008"
    """
    if val is None:
        return ''
    s = str(val)
    # Replace unicode non-breaking / zero-width spaces with normal space
    s = s.replace('\xa0', ' ').replace('\u200b', '').replace('\ufeff', '')
    # Remove ASCII control characters
    s = ''.join(ch for ch in s if ord(ch) >= 0x20)
    s = s.strip()

    # Strip outer quotes Excel adds when copying cells containing commas (e.g., "1,008.00")
    if len(s) >= 2 and s.startswith('"') and s.endswith('"'):
        s = s[1:-1].strip()

    # If the cell looks like a formatted number with commas/decimals (e.g. 1,008.00 or 1008.00),
    # convert it to clean General format (1008) while preserving leading-zero text IDs (e.g. 00123)
    if re.fullmatch(r'-?[\d,]+\.\d+', s):
        raw_num = s.replace(',', '')
        try:
            f_val = float(raw_num)
            if f_val.is_integer():
                return str(int(f_val))
            return str(f_val)
        except ValueError:
            pass
    elif re.fullmatch(r'-?\d{1,3}(?:,\d{3})+', s):
        return s.replace(',', '')

    return s

def normalize_qty_general(val):
    """
    Extra-strict numeric cleanup specifically for Each Qty:
    Handles currency symbols, commas, trailing decimals, or accounting parentheses e.g. (5) -> -5.
    """
    s = clean_cell_to_general(val)
    if not s:
        return ''
    # Handle accounting negative format "(100)" -> "-100"
    if s.startswith('(') and s.endswith(')'):
        s = '-' + s[1:-1]
    cleaned = re.sub(r'[^\d.-]', '', s)
    if not cleaned or cleaned in ('-', '.', '-.'):
        return s
    try:
        num = float(cleaned)
        if num.is_integer():
            return str(int(num))
        return str(num)
    except ValueError:
        return s

def tsv_to_standardized_general_df(raw_text):
    """
    1. Splits pasted lines strictly by newline and tab (never lets quotes swallow rows).
    2. Standardizes every cell to plain General text immediately.
    3. Pads or aligns jagged rows to match the header column count.
    """
    lines = [line for line in raw_text.splitlines() if line.strip() != '']
    if not lines:
        return pd.DataFrame(), b""

    raw_rows = [line.split('\t') for line in lines]

    headers = [clean_cell_to_general(h) for h in raw_rows[0]]
    num_cols = len(headers)

    standardized_rows = []
    for row in raw_rows[1:]:
        cleaned_row = [clean_cell_to_general(cell) for cell in row]
        if len(cleaned_row) < num_cols:
            cleaned_row.extend([''] * (num_cols - len(cleaned_row)))
        elif len(cleaned_row) > num_cols:
            cleaned_row = cleaned_row[:num_cols]
        standardized_rows.append(cleaned_row)

    df_general = pd.DataFrame(standardized_rows, columns=headers, dtype=str)

    # Create downloadable General-standardized CSV backup
    backup_buffer = StringIO()
    df_general.to_csv(backup_buffer, index=False)
    backup_bytes = backup_buffer.getvalue().encode('utf-8')

    return df_general, backup_bytes

# =========================
# Date Parser → MM/DD/YYYY
# =========================
def parse_to_mm_dd_yyyy(date_input):
    if pd.isna(date_input) or str(date_input).strip() == '':
        return None
    date_str = clean_cell_to_general(date_input)
    if date_str.lower() in ('nan', 'null', 'none', ''):
        return None

    auto_formats = [
        "%m/%d/%Y", "%m-%d-%Y", "%Y-%m-%d",
        "%d/%m/%Y", "%d-%m-%Y",
        "%m/%d/%y",
        "%d-%b-%Y", "%d-%b-%y",
        "%d %b %Y", "%b %d, %Y",
        "%Y-%m-%d %H:%M:%S"
    ]
    
    for fmt in auto_formats:
        try:
            dt = datetime.strptime(date_str, fmt)
            if "%y" in fmt and dt.year < 1900:
                dt = dt.replace(year=dt.year + 100)
            return dt.strftime("%m/%d/%Y")
        except ValueError:
            continue
    return None

# =========================
# Helper Functions
# =========================
def trim_text(val, max_len):
    if pd.isna(val) or val == '' or val is None:
        return ''
    return str(val)[:max_len]

def safe_value(row, col):
    val = row.get(col, '')
    if pd.isna(val) or val == '' or val is None or str(val).lower() in ('nan', 'null'):
        return ''
    return str(val)

def standardize_headers(df):
    mapping = {}
    for std_col, synonyms in COLUMN_SYNONYMS.items():
        for col in df.columns:
            if str(col).strip().lower() in [s.lower() for s in synonyms]:
                mapping[col] = std_col
                break
    df.rename(columns=mapping, inplace=True)
    return df

def clean_ansi_content(csv_bytes):
    """
    Remove all control characters except CR (0x0D), LF (0x0A), and TAB (0x09).
    """
    cleaned = bytes([b for b in csv_bytes if b >= 0x20 or b in (0x09, 0x0A, 0x0D)])
    removed_count = len(csv_bytes) - len(cleaned)
    if removed_count > 0:
        st.info(f"🧹 Removed {removed_count} control character(s) to ensure ANSI compatibility")
    return cleaned

# =========================
# Main Processing Function
# =========================
def process_tsv(raw_text):
    try:
        df, normalized_backup_bytes = tsv_to_standardized_general_df(raw_text)
    except Exception as e:
        st.error(f"❌ Failed to standardize pasted data: {e}")
        return None, None, None, None, 0

    if df.empty:
        st.error("❌ No data rows found below the header.")
        return None, None, None, None, 0

    total_input_rows = len(df)
    df = df.replace({'nan': '', 'NaN': '', 'NAN': '', 'null': '', 'None': ''}).fillna('')
    df = standardize_headers(df)

    required_cols = ['Sales Order No.', 'Item No.', 'Each Qty', 'CLIENT', 'WHSE', 'Pick Date']
    missing_required = [col for col in required_cols if col not in df.columns]
    if missing_required:
        st.error(f"❌ Missing required columns after mapping: {missing_required}")
        return None, None, None, df, total_input_rows

    optional_cols = [
        'Ship To', 'Ship To Name 2', 'Street', 'City', 'state', 'Zip Code',
        'Country/Region', 'Customer PO', 'Pro Number', 'Ship To Code', 'SCAC',
        'Reference 1', 'Reference 2', 'Carrier'
    ]
    for col in optional_cols:
        if col not in df.columns:
            df[col] = ''

    # Apply extra General-format cleanup on quantity & date columns
    df['Each Qty'] = df['Each Qty'].apply(normalize_qty_general)
    df['Pick Date Clean'] = df['Pick Date'].apply(parse_to_mm_dd_yyyy)

    output_rows = []
    failed_rows = []
    audit_records = []

    for idx, row in df.iterrows():
        so = safe_value(row, 'Sales Order No.').strip()
        item = safe_value(row, 'Item No.').strip()
        qty_str = safe_value(row, 'Each Qty').strip()
        client = safe_value(row, 'CLIENT').strip()
        whse = safe_value(row, 'WHSE').strip()
        pick_date = row['Pick Date Clean']
        customer_po = safe_value(row, 'Customer PO').strip()
        pro_number = safe_value(row, 'Pro Number').strip()
        ship_to_code = safe_value(row, 'Ship To Code').strip()
        scac = safe_value(row, 'SCAC').strip()
        ship_to_name_2 = safe_value(row, 'Ship To Name 2').strip()
        reference_1 = safe_value(row, 'Reference 1').strip()
        reference_2 = safe_value(row, 'Reference 2').strip()
        carrier = safe_value(row, 'Carrier').strip()

        reasons = []
        if not so: reasons.append("Sales Order No. missing")
        if not item: reasons.append("Item No. missing")
        if not qty_str: reasons.append("Each Qty missing")
        if not client: reasons.append("CLIENT missing")
        if not whse: reasons.append("WHSE missing")
        if pick_date is None: reasons.append(f"Pick Date invalid ('{safe_value(row, 'Pick Date')}')")

        if reasons:
            failed_rows.append((idx + 2, "; ".join(reasons)))
            continue

        try:
            qty = int(round(float(qty_str)))
        except (ValueError, TypeError):
            failed_rows.append((idx + 2, f"Each Qty {repr(qty_str)} is not a valid number"))
            continue

        # Build output row A–Z + AA–AZ
        out_row = {chr(65 + i): '' for i in range(26)}
        out_row.update({f"A{chr(65+i)}": '' for i in range(26)})

        # Populate columns
        out_row['A'] = 'BC'
        out_row['B'] = trim_text(client, 10)
        out_row['C'] = trim_text(so, 30)
        out_row['D'] = trim_text(customer_po, 30)
        out_row['F'] = pick_date
        out_row['H'] = trim_text(ship_to_code, 10)
        out_row['I'] = trim_text(safe_value(row, 'Ship To'), 45)
        out_row['J'] = trim_text(ship_to_name_2, 45)
        out_row['K'] = trim_text(safe_value(row, 'Street'), 30)
        out_row['M'] = trim_text(safe_value(row, 'City'), 20)
        out_row['N'] = trim_text(safe_value(row, 'state'), 10)
        out_row['O'] = trim_text(safe_value(row, 'Zip Code'), 10)
        out_row['P'] = trim_text(safe_value(row, 'Country/Region'), 10)
        out_row['Q'] = trim_text(scac, 10)
        out_row['R'] = trim_text(carrier, 30)
        out_row['T'] = trim_text(pro_number, 30)
        out_row['U'] = trim_text(reference_1, 30)
        out_row['V'] = trim_text(reference_2, 30)
        out_row['X'] = trim_text(item, 20)
        out_row['Y'] = qty
        out_row['AJ'] = trim_text(whse, 10)

        output_rows.append(out_row)
        audit_records.append({
            'Customer PO': customer_po if customer_po else '(No PO)',
            'Sales Order No.': so,
            'Item No.': item,
            'Qty': qty
        })

    # Always alert if any rows were skipped (extra CSR protection)
    if failed_rows:
        st.error(f"🚨 ALERT: {len(failed_rows)} row(s) were skipped! Review below before using the CSV:")
        for rnum, reason in failed_rows:
            st.text(f"Row {rnum}: {reason}")

    if not output_rows:
        st.error("❌ No valid rows found.")
        return None, None, normalized_backup_bytes, df, total_input_rows

    return pd.DataFrame(output_rows), pd.DataFrame(audit_records), normalized_backup_bytes, df, total_input_rows

# =========================
# Streamlit UI
# =========================
st.set_page_config(page_title="TSV to ANSI CSV Converter", layout="wide")
st.title("🚛 TSV to Outbound ANSI CSV Converter")
st.markdown("""
Paste your **tab-separated** data below. Every cell is automatically **standardized to plain General format** first (stripping Excel Number, Currency, Accounting formatting, quotes, commas, and hidden characters), verified with **per-PO totals**, and exported as an **ANSI-safe CSV**.

**Required columns:** `Client`, `WHSE`, `Reference`, `Pick Date`, `name`, `item`, `qty`, `Customer PO`  

**Optional columns:**  
- `Pro Number` → **Column T** | `Ship To Code` → **Column H** | `SCAC` → **Column Q** | `Carrier` → **Column R**  
- `Ship To Name 2` / `Phone` → **Column J** | `Reference 1` → **Column U** | `Reference 2` → **Column V**  
""")

raw_data = st.text_area("Paste your TSV data:", height=300)

if st.button("✅ Process & Verify Data"):
    if not raw_data.strip():
        st.warning("⚠️ Please paste your data.")
    else:
        df_out, audit_df, normalized_backup_bytes, df_standardized, total_input_rows = process_tsv(raw_data)
        if df_out is not None:
            # 1. CSR Protection: Row Count & Per-PO Quantity Verification
            st.subheader("🛡️ CSR Verification Summary")
            
            col1, col2, col3, col4 = st.columns(4)
            col1.metric("Input Data Rows", total_input_rows)
            col2.metric("Processed Rows", len(df_out), delta=len(df_out) - total_input_rows)
            col3.metric("Unique POs", audit_df['Customer PO'].nunique())
            col4.metric("Grand Total Qty", f"{audit_df['Qty'].sum():,}")

            # Group by Customer PO (and Sales Order No.) to verify line counts & qty totals
            po_summary = (
                audit_df.groupby(['Customer PO', 'Sales Order No.'], as_index=False)
                .agg(
                    Line_Count=('Item No.', 'count'),
                    Unique_SKUs=('Item No.', 'nunique'),
                    Total_Qty=('Qty', 'sum')
                )
            )
            st.markdown("**Totals per PO (Double-Check Against Source):**")
            st.dataframe(po_summary, use_container_width=True, hide_index=True)

            # 2. Generate ANSI CSV from the standardized DataFrame
            csv_string = df_out.to_csv(
                index=False, 
                header=False, 
                sep=',', 
                encoding='cp1252', 
                errors='replace',
                lineterminator='\r\n'
            )
            csv_bytes = csv_string.encode('cp1252', errors='replace')
            cleaned_csv_bytes = clean_ansi_content(csv_bytes)

            # 3. Download Buttons
            dl_col1, dl_col2 = st.columns(2)
            with dl_col1:
                st.download_button(
                    label="⬇️ Download Outbound ANSI CSV (s_output.csv)",
                    data=cleaned_csv_bytes,
                    file_name="s_output.csv",
                    mime="text/csv",
                    type="primary"
                )
            with dl_col2:
                st.download_button(
                    label="📊 Download General-Standardized Base (.csv)",
                    data=normalized_backup_bytes,
                    file_name="standardized_general_base.csv",
                    mime="text/csv"
                )

            st.caption(f"📄 CSV Output size: {len(cleaned_csv_bytes):,} bytes (ANSI/Windows-1252 encoded with CRLF)")

            with st.expander("🔍 Preview Standardized Input (General Format)"):
                st.dataframe(df_standardized, use_container_width=True)

            if st.checkbox("Show preview of final output CSV rows"):
                st.dataframe(df_out, use_container_width=True)
