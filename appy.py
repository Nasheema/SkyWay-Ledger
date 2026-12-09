from datetime import date, datetime, timedelta
import io
import gspread
from oauth2client.service_account import ServiceAccountCredentials
import pandas as pd
import streamlit as st

# --- DEFAULT CURRENCY RATE (TSH per 1 USD) ---
DEFAULT_TSH_PER_USD = 2650.0

# --- CUSTOM NAVY & GOLD TWO-AIRCRAFT + PILOT SVG ICON ---
AIRCRAFT_SVG = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" width="64" height="64">
  <rect width="100" height="100" rx="22" fill="#1E3A8A"/>
  <!-- Left small aircraft -->
  <path d="M22 46 L26 56 L38 61 L38 64 L26 62 L26 69 L30 72 L30 74 L22 72.5 L14 74 L14 72 L18 69 L18 62 L6 64 L6 61 L18 56 Z" fill="#FFFFFF"/>
  <!-- Right small aircraft -->
  <path d="M78 46 L82 56 L94 61 L94 64 L82 62 L82 69 L86 72 L86 74 L78 72.5 L70 74 L70 72 L74 69 L74 62 L62 64 L62 61 L74 56 Z" fill="#FFFFFF"/>
  <!-- Pilot standing in center -->
  <rect x="44" y="25" width="12" height="3" rx="1.5" fill="#FBBF24"/>
  <circle cx="50" cy="33" r="6" fill="#FDE68A"/>
  <rect x="44" y="40" width="12" height="18" rx="3" fill="#FFFFFF"/>
  <line x1="44" y1="44" x2="39" y2="54" stroke="#FFFFFF" stroke-width="2.5" stroke-linecap="round"/>
  <line x1="56" y1="44" x2="61" y2="54" stroke="#FFFFFF" stroke-width="2.5" stroke-linecap="round"/>
  <rect x="44" y="49" width="12" height="2.2" fill="#FBBF24"/>
  <line x1="47" y1="58" x2="47" y2="73" stroke="#FBBF24" stroke-width="3" stroke-linecap="round"/>
  <line x1="53" y1="58" x2="53" y2="73" stroke="#FBBF24" stroke-width="3" stroke-linecap="round"/>
</svg>
"""

st.set_page_config(
    page_title="Skyway Aviation Ledger",
    page_icon="✈️",
    layout="wide",
)


def format_usd(amount: float) -> str:
    return f"-${abs(amount):,.2f}" if amount < 0 else f"${amount:,.2f}"


# --- SIMPLE PRIVATE ACCESS LOCK ---
if "authenticated" not in st.session_state:
    st.session_state.authenticated = False

# Set your real APP_PASSWORD inside Streamlit Cloud Secrets (never inside GitHub)
APP_PASSWORD = st.secrets.get("APP_PASSWORD", "5555")

if not st.session_state.authenticated:
    col_l, col_c, col_r = st.columns([1, 2, 1])
    with col_c:
        st.markdown(
            f"<div style='text-align:center;'>{AIRCRAFT_SVG}</div>",
            unsafe_allow_html=True,
        )
        st.markdown(
            "<h2 style='text-align:center; color:#1E3A8A;'>Skyway Aviation Ledger</h2>",
            unsafe_allow_html=True,
        )
        st.info("Private Executive Financial Suite — Authorized Entry Only")
        pwd = st.text_input("Enter Private Access PIN / Password", type="password")
        if st.button("Unlock Ledger", use_container_width=True):
            if pwd == str(APP_PASSWORD):
                st.session_state.authenticated = True
                st.rerun()
            else:
                st.error("Incorrect PIN. Please try again.")
    st.stop()


# --- GOOGLE SHEETS CLOUD SYNC ---
@st.cache_resource
def init_gsheets():
    scope = [
        "https://spreadsheets.google.com/feeds",
        "https://www.googleapis.com/auth/drive",
    ]
    creds_dict = dict(st.secrets["gcp_service_account"])
    creds = ServiceAccountCredentials.from_json_keyfile_dict(creds_dict, scope)
    return gspread.authorize(creds)


try:
    gc = init_gsheets()
    sh = gc.open("Skyway Aviation Ledger")
    CLOUD_ACTIVE = True
except Exception:
    CLOUD_ACTIVE = False


def load_sheet(tab_name, cols):
    if CLOUD_ACTIVE:
        try:
            ws = sh.worksheet(tab_name)
            records = ws.get_all_records()
            if records:
                df = pd.DataFrame(records)
                for c in cols:
                    if c not in df.columns:
                        df[c] = ""
                return df[cols].reset_index(drop=True)
        except Exception:
            pass
    return pd.DataFrame(columns=cols)


def sync_sheet(tab_name, df):
    if not df.empty:
        if "Date" in df.columns:
            df["Date"] = pd.to_datetime(df["Date"], errors="coerce").dt.strftime(
                "%Y-%m-%d"
            )
            sort_cols = ["Date", "Time"] if "Time" in df.columns else ["Date"]
            df = df.sort_values(by=sort_cols, ascending=True).reset_index(drop=True)
    if CLOUD_ACTIVE:
        try:
            ws = sh.worksheet(tab_name)
            ws.clear()
            ws.update([df.columns.tolist()] + df.astype(str).values.tolist())
        except Exception as e:
            st.error(f"Cloud sync warning ({tab_name}): {e}")
    return df.reset_index(drop=True)


# --- TSH + AUTO-CONVERTED USD AMOUNT INPUT HELPER ---
def usd_amount_widget(key_prefix):
    st.markdown("##### 💵 Amount (TSH → Auto USD)")
    c_tsh, c_rate, c_usd = st.columns([2, 1, 1.5])

    tsh_val = c_tsh.number_input(
        "Amount in TSH",
        min_value=0.0,
        step=50000.0,
        format="%.0f",
        key=f"{key_prefix}_tsh_amt",
    )
    rate_val = c_rate.number_input(
        "Rate (TSH / $1)",
        min_value=1.0,
        value=DEFAULT_TSH_PER_USD,
        step=50.0,
        format="%.0f",
        key=f"{key_prefix}_fx_rate",
    )

    auto_usd = round(tsh_val / rate_val, 2) if rate_val > 0 else 0.0

    manual_usd_override = c_usd.checkbox(
        "Enter USD manually",
        value=False,
        key=f"{key_prefix}_usd_manual_chk",
    )

    if manual_usd_override:
        usd_val = st.number_input(
            "Manual Amount in USD ($)",
            min_value=0.0,
            value=auto_usd,
            step=10.0,
            format="%.2f",
            key=f"{key_prefix}_usd_manual_val",
        )
    else:
        usd_val = auto_usd
        st.caption(
            f"Auto-calculated USD: **{format_usd(usd_val)}** "
            f"(approx. **${round(usd_val):,}**) at {rate_val:,.0f} TSH/$1"
        )

    return usd_val, tsh_val


# --- ALTERNATING MONTH ROW SHADING ---
def style_alternating_months(df):
    if df.empty or "Date" not in df.columns:
        return df.style

    def row_color(row):
        try:
            month_num = pd.to_datetime(row["Date"]).month
            bg = "#EFF6FF" if month_num % 2 == 1 else "#FFFFFF"
            return [f"background-color: {bg}; color: #1E3A8A;" for _ in row]
        except Exception:
            return ["" for _ in row]

    return df.style.apply(row_color, axis=1)


# --- FILE ATTACHMENT HELPER ---
def attachment_widget(key_prefix):
    st.markdown("##### 📎 Attachments (Receipt Photo & Up to 2 Excel/CSV Lists)")
    col_p, col_e1, col_e2 = st.columns(3)
    photo_file = col_p.file_uploader(
        "Attach Slip / Receipt Photo",
        type=["png", "jpg", "jpeg"],
        key=f"{key_prefix}_photo",
    )
    excel_1 = col_e1.file_uploader(
        "Attach Excel/CSV #1 (e.g., Spare Parts)",
        type=["xlsx", "xls", "csv"],
        key=f"{key_prefix}_xl1",
    )
    excel_2 = col_e2.file_uploader(
        "Attach Excel/CSV #2 (Optional)",
        type=["xlsx", "xls", "csv"],
        key=f"{key_prefix}_xl2",
    )

    attached_names = []
    if photo_file:
        st.session_state.attachments_store[photo_file.name] = photo_file.getvalue()
        attached_names.append(f"📷 {photo_file.name}")
    if excel_1:
        st.session_state.attachments_store[excel_1.name] = excel_1.getvalue()
        attached_names.append(f"📊 {excel_1.name}")
    if excel_2:
        st.session_state.attachments_store[excel_2.name] = excel_2.getvalue()
        attached_names.append(f"📊 {excel_2.name}")

    return ", ".join(attached_names) if attached_names else "None"


# --- INITIALIZE DATA TABLES (USD ONLY) ---
if "attachments_store" not in st.session_state:
    st.session_state.attachments_store = {}

INCOME_COLS = [
    "Date",
    "Time",
    "Aircraft",
    "Source",
    "Route",
    "Client",
    "USD ($)",
    "Attachments",
]
EXPENSE_COLS = [
    "Date",
    "Time",
    "Category",
    "Subsection / Details",
    "Aircraft / Property",
    "Agent / Branch / Vendor",
    "USD ($)",
    "Attachments",
]
INSURANCE_COLS = [
    "Aircraft",
    "Insurer",
    "Start Date",
    "End Date",
    "USD ($)",
    "Attachments",
]
PETTY_COLS = [
    "Date",
    "Time",
    "Description",
    "Inflow (USD)",
    "Outflow (USD)",
    "Balance (USD)",
]

if "income_df" not in st.session_state:
    st.session_state.income_df = load_sheet("Income", INCOME_COLS)
if "expense_df" not in st.session_state:
    st.session_state.expense_df = load_sheet("Expenses", EXPENSE_COLS)
if "insurance_df" not in st.session_state:
    st.session_state.insurance_df = load_sheet("Insurance", INSURANCE_COLS)
if "petty_df" not in st.session_state:
    st.session_state.petty_df = load_sheet("PettyCash", PETTY_COLS)

# --- CALCULATE TOTALS ---
inc_usd = (
    pd.to_numeric(st.session_state.income_df["USD ($)"], errors="coerce").sum()
    if not st.session_state.income_df.empty
    else 0.0
)
exp_usd = (
    pd.to_numeric(st.session_state.expense_df["USD ($)"], errors="coerce").sum()
    if not st.session_state.expense_df.empty
    else 0.0
)
ins_usd = (
    pd.to_numeric(
        st.session_state.insurance_df["USD ($)"], errors="coerce"
    ).sum()
    if not st.session_state.insurance_df.empty
    else 0.0
)
total_out_usd = exp_usd + ins_usd
net_usd = inc_usd - total_out_usd

# --- HEADER ---
h_col1, h_col2 = st.columns([1, 10])
with h_col1:
    st.markdown(AIRCRAFT_SVG, unsafe_allow_html=True)
with h_col2:
    st.title("Skyway Aviation Ledger")
    status_badge = (
        "🟢 Cloud Google Sheets Sync Active"
        if CLOUD_ACTIVE
        else "🟡 Local Session Mode (Connect Google Sheets Secrets for Cloud Sync)"
    )
    st.caption(f"Aviation Ledger (USD) | {status_badge}")

# --- NAVIGATION & SIDEBAR QUICK TOTALS ---
menu = st.sidebar.radio(
    "Navigation",
    [
        "📊 Executive Dashboard",
        "💰 Income & Revenue Entry",
        "🧾 Operating Expenses Entry",
        "✏️ Edit / Delete Entries",
        "🛡️ Aircraft Insurance & Alerts",
        "💵 Petty Cash Tracker",
        "📂 View & Download Attachments",
    ],
)

st.sidebar.markdown("---")
st.sidebar.caption("Quick Totals (USD)")
st.sidebar.metric("Total Income", format_usd(inc_usd))
st.sidebar.metric("Total Expenses", format_usd(total_out_usd))
st.sidebar.metric("Net Profit", format_usd(net_usd))

# ==============================================================================
# 1. EXECUTIVE DASHBOARD
# ==============================================================================
if menu == "📊 Executive Dashboard":
    st.header("📊 Executive Dashboard")

    if not st.session_state.insurance_df.empty:
        today = date.today()
        for _, row in st.session_state.insurance_df.iterrows():
            try:
                end_d = pd.to_datetime(row["End Date"]).date()
                days_left = (end_d - today).days
                if days_left <= 30:
                    st.warning(
                        f"⚠️ **INSURANCE RENEWAL ALERT:** {row['Aircraft']}"
                        f" ({row['Insurer']}) expires in **{days_left} days**"
                        f" ({row['End Date']})!"
                    )
            except Exception:
                pass

    st.markdown("---")
    st.subheader("📤 Generate Weekly, Monthly & Yearly Backup Report")
    today_date = date.today()
    report_period = st.selectbox(
        "Report Period",
        ["Custom Range", "Weekly", "Monthly", "Yearly"],
    )

    if report_period == "Weekly":
        default_from = today_date - timedelta(days=6)
        default_to = today_date
    elif report_period == "Monthly":
        default_from = today_date.replace(day=1)
        default_to = today_date
    elif report_period == "Yearly":
        default_from = today_date.replace(month=1, day=1)
        default_to = today_date
    else:
        default_from = today_date.replace(day=1)
        default_to = today_date

    rep_col1, rep_col2 = st.columns(2)
    start_filter = rep_col1.date_input(
        "Report From Date",
        value=default_from,
        key=f"rep_from_{report_period}",
    )
    end_filter = rep_col2.date_input(
        "Report To Date",
        value=default_to,
        key=f"rep_to_{report_period}",
    )

    inc_export = st.session_state.income_df.copy()
    exp_export = st.session_state.expense_df.copy()
    if not inc_export.empty:
        inc_export = inc_export[
            (inc_export["Date"] >= str(start_filter))
            & (inc_export["Date"] <= str(end_filter))
        ]
    if not exp_export.empty:
        exp_export = exp_export[
            (exp_export["Date"] >= str(start_filter))
            & (exp_export["Date"] <= str(end_filter))
        ]

    excel_buffer = io.BytesIO()
    with pd.ExcelWriter(excel_buffer, engine="openpyxl") as writer:
        inc_export.to_excel(writer, sheet_name="Income", index=False)
        exp_export.to_excel(writer, sheet_name="Expenses", index=False)
        st.session_state.insurance_df.to_excel(
            writer, sheet_name="Insurance", index=False
        )
        st.session_state.petty_df.to_excel(
            writer, sheet_name="Petty_Cash", index=False
        )

    st.download_button(
        label="📥 Download Complete Excel Backup (.xlsx)",
        data=excel_buffer.getvalue(),
        file_name=f"Skyway_Aviation_Ledger_{report_period}_Report_{start_filter}_to_{end_filter}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        use_container_width=True,
    )

    st.subheader("Income Ledger")
    st.dataframe(
        style_alternating_months(st.session_state.income_df),
        use_container_width=True,
    )

    st.subheader("Expenses Ledger")
    st.dataframe(
        style_alternating_months(st.session_state.expense_df),
        use_container_width=True,
    )

    st.markdown("---")
    st.subheader("📊 Income vs. Expenses Overview & Bottom Summary (USD)")
    overview_df = pd.DataFrame(
        {
            "Type": ["Income", "Expenses"],
            "USD ($)": [inc_usd, total_out_usd],
        }
    ).set_index("Type")
    st.bar_chart(overview_df)

    petty_bal = (
        float(
            pd.to_numeric(
                st.session_state.petty_df["Balance (USD)"], errors="coerce"
            ).iloc[-1]
        )
        if not st.session_state.petty_df.empty
        else 0.0
    )

    summary_table = pd.DataFrame(
        [
            {
                "Income Entries": len(st.session_state.income_df),
                "Total Income (USD)": format_usd(inc_usd),
                "Expense Entries": len(st.session_state.expense_df),
                "Total Expenses & Insurance (USD)": format_usd(total_out_usd),
                "Petty Cash Balance (USD)": format_usd(petty_bal),
                "Net Profit (USD)": format_usd(net_usd),
            }
        ]
    )
    st.dataframe(summary_table, use_container_width=True, hide_index=True)

# ==============================================================================
# 2. INCOME & REVENUE ENTRY
# ==============================================================================
elif menu == "💰 Income & Revenue Entry":
    st.header("💰 Add Income / Charter Revenue (TSH → USD)")
    c1, c2, c3, c4 = st.columns(4)
    now_dt = datetime.now()
    entry_date = c1.date_input("Transaction Date", value=now_dt.date())
    entry_time = c2.time_input(
        "Transaction Time", value=now_dt.time().replace(microsecond=0)
    )
    aircraft = c3.text_input("Aircraft Registration (e.g., 5H-XXX)")
    source = c4.selectbox(
        "Revenue Source",
        [
            "Charter Flight",
            "Wet Lease",
            "Dry Lease",
            "Hangar / Office Rental",
            "Cargo / Medical Evac",
            "Other Revenue",
        ],
    )
    r_col1, r_col2 = st.columns(2)
    route = r_col1.text_input("Route (e.g., DAR - JRO - DAR)")
    client = r_col2.text_input("Client / Charter Broker Name")

    u_val, tsh_val = usd_amount_widget("inc")
    att_str = attachment_widget("inc")

    if st.button("💾 Save Income Entry", use_container_width=True):
        client_display = (
            f"{client} (TSH {tsh_val:,.0f})"
            if client and tsh_val > 0
            else (f"TSH {tsh_val:,.0f}" if tsh_val > 0 else client)
        )
        new_row = pd.DataFrame(
            [[
                str(entry_date),
                entry_time.strftime("%H:%M"),
                aircraft,
                source,
                route.strip(),
                client_display,
                round(u_val, 2),
                att_str,
            ]],
            columns=INCOME_COLS,
        )
        st.session_state.income_df = pd.concat(
            [st.session_state.income_df, new_row], ignore_index=True
        )
        st.session_state.income_df = sync_sheet(
            "Income", st.session_state.income_df
        )
        st.success(
            f"Income saved: TSH {tsh_val:,.0f} → {format_usd(round(u_val, 2))}!"
        )

    st.subheader("Recorded Income")
    st.dataframe(
        style_alternating_months(st.session_state.income_df),
        use_container_width=True,
    )

# ==============================================================================
# 3. OPERATING EXPENSES ENTRY
# ==============================================================================
elif menu == "🧾 Operating Expenses Entry":
    st.header("🧾 Add Operating Expense (TSH → USD)")

    c1, c2, c3 = st.columns(3)
    now_dt = datetime.now()
    exp_date = c1.date_input("Expense Date", value=now_dt.date())
    exp_time = c2.time_input(
        "Expense Time", value=now_dt.time().replace(microsecond=0)
    )
    category = c3.selectbox(
        "Expense Category",
        [
            "Puma Energy Fuel Credit Card",
            "Aircraft Fuel",
            "Maintenance & Spare Parts",
            "Crew Salaries & Night Stop Allowances",
            "Hotel for Staff",
            "Landing, Parking & Passenger Departure Tax",
            "Navigation & Safety Fees",
            "Office & Hangar Rent",
            "Other Operational Expense",
        ],
    )

    # Dynamic Subsections & Agent/Branch fields per Category
    if category == "Puma Energy Fuel Credit Card":
        p1, p2, p3 = st.columns(3)
        card_txn_type = p1.selectbox(
            "Puma Card Transaction Type",
            ["Fuel Uplift / Dispense", "Card Top-Up / Settlement", "Card Fee"],
        )
        liters = p2.number_input("Fuel Liters (if uplift)", min_value=0.0, step=10.0)
        agent_branch = p3.text_input("Agent / Branch Name (e.g., Puma JNIA / HQ)")
        sub_detail = f"{card_txn_type} ({liters} L)"
    elif category == "Aircraft Fuel":
        f1, f2, f3 = st.columns(3)
        sub_choice = f1.selectbox(
            "Fuel Type & Top-Up",
            ["Jet A-1 Uplift", "Avgas Uplift", "Fuel Card Top-Up"],
        )
        liters = f2.number_input("Fuel Quantity (Liters)", min_value=0.0, step=10.0)
        fuel_route = f3.text_input("Route (e.g., DAR - JRO - DAR)")
        agent_branch = st.text_input("Agent / Branch / Supplier")
        route_str = f" | Route: {fuel_route.strip()}" if fuel_route.strip() else ""
        sub_detail = f"{sub_choice} ({liters} L){route_str}"
    elif category == "Maintenance & Spare Parts":
        sub_detail = st.selectbox(
            "Maintenance Subsection",
            [
                "Line Maintenance",
                "Route Maintenance",
                "Intermediate Check (A/B)",
                "Heavy Maintenance (C-Check)",
                "Complete Overhaul (D-Check)",
                "Spare Parts Purchase (Attach Excel List Below)",
                "Unscheduled Repair",
            ],
        )
        agent_branch = st.text_input("MRO / Agent / Branch")
    elif category == "Crew Salaries & Night Stop Allowances":
        crew_sub = st.selectbox(
            "Crew Subsection",
            [
                "Pilot Base Salary",
                "Cabin Crew Salary",
                "Night Stop Allowance",
                "Flight Per Diem / Duty Allowance",
                "Engineer / Ground Staff Salary",
            ],
        )
        if crew_sub == "Night Stop Allowance":
            ns1, ns2 = st.columns(2)
            hotel_place = ns1.text_input("Hotel / Place")
            crew_name = ns2.text_input("Crew Name")
            ns3, ns4 = st.columns(2)
            crew_location = ns3.text_input("Location")
            room_nights = ns4.number_input(
                "Number of Room Nights", min_value=1, step=1, key="ns_room_nights"
            )
            agent_branch = st.text_input("Hotel / Base / Branch", value=hotel_place)
            sub_detail = (
                f"Night Stop Allowance ({room_nights} nights) - {crew_name} | "
                f"Hotel: {hotel_place} | Location: {crew_location}"
            )
        else:
            sub_detail = crew_sub
            agent_branch = st.text_input("Base / Branch / Crew Name")
    elif category == "Hotel for Staff":
        nights = st.number_input("Number of Room Nights", min_value=1, step=1)
        staff_names = st.text_input("Staff / Crew Names & Location")
        agent_branch = st.text_input("Hotel / Agent / Branch")
        sub_detail = f"Hotel for Staff ({nights} nights) - {staff_names}"
    elif category == "Landing, Parking & Passenger Departure Tax":
        sub_detail = st.selectbox(
            "Airport & Passenger Fee Subsection",
            [
                "Landing Fee",
                "Aircraft Parking Fee",
                "Landing Fee + Parking Fee",
                "Departure Tax for Passengers",
                "Ground Handling / Ramp Fee",
            ],
        )
        agent_branch = st.text_input("Airport / Handling Agent / Branch")
    elif category == "Navigation & Safety Fees":
        sub_detail = st.selectbox(
            "Navigation & Safety Subsection",
            [
                "En-Route Navigation Fee",
                "Terminal / Approach Charge",
                "Safety Fees (NCAA / TCAA / CAA)",
                "Overflight Permit Fee",
            ],
        )
        agent_branch = st.text_input("Authority / Agent / Branch")
    elif category == "Office & Hangar Rent":
        sub_detail = st.selectbox(
            "Rent Subsection",
            [
                "Head Office Monthly Rent",
                "Airport Hangar / Apron Rent",
                "Office Utilities & Internet",
            ],
        )
        agent_branch = st.text_input("Property / Landlord / Branch")
    else:
        sub_detail = st.text_input("Specify Expense Details")
        agent_branch = st.text_input("Agent / Branch / Vendor")

    ac_or_prop = st.text_input(
        "Aircraft Registration or Office / Card Reference (e.g., 5H-XXX / Puma Card #)"
    )

    u_val, tsh_val = usd_amount_widget("exp")
    att_str = attachment_widget("exp")

    if st.button("💾 Save Expense Entry", use_container_width=True):
        final_sub_detail = (
            f"{sub_detail} | TSH {tsh_val:,.0f}" if tsh_val > 0 else sub_detail
        )
        new_row = pd.DataFrame(
            [[
                str(exp_date),
                exp_time.strftime("%H:%M"),
                category,
                final_sub_detail,
                ac_or_prop,
                agent_branch,
                round(u_val, 2),
                att_str,
            ]],
            columns=EXPENSE_COLS,
        )
        st.session_state.expense_df = pd.concat(
            [st.session_state.expense_df, new_row], ignore_index=True
        )
        st.session_state.expense_df = sync_sheet(
            "Expenses", st.session_state.expense_df
        )
        st.success(
            f"Expense saved: TSH {tsh_val:,.0f} → {format_usd(round(u_val, 2))}!"
        )

    st.subheader("Recorded Expenses")
    st.dataframe(
        style_alternating_months(st.session_state.expense_df),
        use_container_width=True,
    )

# ==============================================================================
# 4. EDIT OR DELETE INCOME & EXPENSES BY ROW NUMBER
# ==============================================================================
elif menu == "✏️ Edit / Delete Entries":
    st.header("✏️ Edit or Delete Income & Expenses by Row Number")
    st.info(
        "Choose Income Ledger or Expenses Ledger, check the Row # in the table"
        " below, and enter the Row # to edit or delete."
    )

    target_ledger = st.selectbox(
        "Choose Ledger",
        ["Income Ledger", "Expenses Ledger"],
        key="edit_target_ledger",
    )

    if target_ledger == "Income Ledger":
        df_edit = st.session_state.income_df.reset_index(drop=True).copy()
        tab_key = "Income"
        state_key = "income_df"
    else:
        df_edit = st.session_state.expense_df.reset_index(drop=True).copy()
        tab_key = "Expenses"
        state_key = "expense_df"

    if df_edit.empty:
        st.warning(f"No entries recorded in {target_ledger} yet.")
    else:
        display_df = df_edit.copy()
        display_df.insert(0, "Row #", range(1, len(display_df) + 1))
        st.dataframe(
            style_alternating_months(display_df),
            use_container_width=True,
            hide_index=True,
        )

        row_num = st.number_input(
            "Enter Row # to Edit or Delete",
            min_value=1,
            max_value=len(df_edit),
            value=1,
            step=1,
            key=f"row_num_input_{tab_key}",
        )
        row_idx = int(row_num) - 1

        st.subheader(f"Editing Row #{row_num}")
        updated_values = {}
        for col_name in df_edit.columns.tolist():
            current_val = str(df_edit.loc[row_idx, col_name])
            w_key = f"ed_{tab_key}_{row_num}_{col_name}"
            if col_name in ["Date", "Start Date", "End Date"]:
                try:
                    d_obj = pd.to_datetime(current_val).date()
                except Exception:
                    d_obj = date.today()
                updated_values[col_name] = str(
                    st.date_input(f"Edit {col_name}", value=d_obj, key=w_key)
                )
            elif col_name == "USD ($)":
                try:
                    f_val = float(current_val)
                except Exception:
                    f_val = 0.0
                updated_values[col_name] = st.number_input(
                    f"Edit {col_name}", value=f_val, format="%.2f", key=w_key
                )
            else:
                updated_values[col_name] = st.text_input(
                    f"Edit {col_name}", value=current_val, key=w_key
                )

        b1, b2 = st.columns(2)
        if b1.button("✅ Save Edited Changes", use_container_width=True):
            for k, v in updated_values.items():
                df_edit.loc[row_idx, k] = v
            st.session_state[state_key] = sync_sheet(tab_key, df_edit)
            st.success(f"Row #{row_num} updated and synced to Google Sheets!")
            st.rerun()

        if b2.button("🗑️ Delete This Entry Permanently", use_container_width=True):
            df_edit = df_edit.drop(index=row_idx).reset_index(drop=True)
            st.session_state[state_key] = sync_sheet(tab_key, df_edit)
            st.warning(f"Row #{row_num} deleted and synced to Google Sheets.")
            st.rerun()

# ==============================================================================
# 5. AIRCRAFT INSURANCE & RENEWAL ALERTS
# ==============================================================================
elif menu == "🛡️ Aircraft Insurance & Alerts":
    st.header("🛡️ Aircraft Insurance Policies & Renewal Alerts (TSH → USD)")
    c1, c2 = st.columns(2)
    ac = c1.text_input("Aircraft Registration")
    insurer = c2.text_input("Insurance Company")
    c3, c4 = st.columns(2)
    s_date = c3.date_input("Policy Start Date")
    e_date = c4.date_input("Policy End Date (Renewal Due)")

    u_val, tsh_val = usd_amount_widget("ins")
    att_str = attachment_widget("ins")

    if st.button("💾 Save Insurance Policy", use_container_width=True):
        insurer_display = (
            f"{insurer} (TSH {tsh_val:,.0f})"
            if insurer and tsh_val > 0
            else (f"TSH {tsh_val:,.0f}" if tsh_val > 0 else insurer)
        )
        new_row = pd.DataFrame(
            [[
                ac,
                insurer_display,
                str(s_date),
                str(e_date),
                round(u_val, 2),
                att_str,
            ]],
            columns=INSURANCE_COLS,
        )
        st.session_state.insurance_df = pd.concat(
            [st.session_state.insurance_df, new_row], ignore_index=True
        )
        st.session_state.insurance_df = sync_sheet(
            "Insurance", st.session_state.insurance_df
        )
        st.success(
            f"Insurance policy saved: TSH {tsh_val:,.0f} → {format_usd(round(u_val, 2))}!"
        )

    st.dataframe(st.session_state.insurance_df, use_container_width=True)

# ==============================================================================
# 6. PETTY CASH TRACKER
# ==============================================================================
elif menu == "💵 Petty Cash Tracker":
    st.header("💵 Petty Cash Flow (TSH → USD)")
    c1, c2, c3 = st.columns(3)
    now_dt = datetime.now()
    p_date = c1.date_input("Date")
    p_time = c2.time_input(
        "Time", value=now_dt.time().replace(microsecond=0)
    )
    p_desc = c3.text_input("Description")

    c_rate_p, _ = st.columns([1, 3])
    petty_rate = c_rate_p.number_input(
        "Rate (TSH / $1)",
        min_value=1.0,
        value=DEFAULT_TSH_PER_USD,
        step=50.0,
        format="%.0f",
        key="petty_fx_rate",
    )

    c4, c5 = st.columns(2)
    inflow_tsh = c4.number_input(
        "Cash Inflow (TSH)", min_value=0.0, step=50000.0, format="%.0f"
    )
    outflow_tsh = c5.number_input(
        "Cash Outflow (TSH)", min_value=0.0, step=50000.0, format="%.0f"
    )

    inflow = round(inflow_tsh / petty_rate, 2) if petty_rate > 0 else 0.0
    outflow = round(outflow_tsh / petty_rate, 2) if petty_rate > 0 else 0.0
    st.caption(
        f"Converted Inflow: **{format_usd(inflow)}** | Converted Outflow: **{format_usd(outflow)}**"
    )

    if st.button("💾 Add Petty Cash Entry"):
        prev_bal = (
            float(st.session_state.petty_df["Balance (USD)"].iloc[-1])
            if not st.session_state.petty_df.empty
            else 0.0
        )
        new_bal = round(prev_bal + inflow - outflow, 2)
        desc_with_tsh = (
            f"{p_desc} (In: TSH {inflow_tsh:,.0f}, Out: TSH {outflow_tsh:,.0f})"
            if (inflow_tsh > 0 or outflow_tsh > 0)
            else p_desc
        )
        new_row = pd.DataFrame(
            [[
                str(p_date),
                p_time.strftime("%H:%M"),
                desc_with_tsh,
                inflow,
                outflow,
                new_bal,
            ]],
            columns=PETTY_COLS,
        )
        st.session_state.petty_df = pd.concat(
            [st.session_state.petty_df, new_row], ignore_index=True
        )
        st.session_state.petty_df = sync_sheet(
            "PettyCash", st.session_state.petty_df
        )
        st.success("Petty cash updated in USD!")

    st.dataframe(
        style_alternating_months(st.session_state.petty_df),
        use_container_width=True,
    )

# ==============================================================================
# 7. VIEW & DOWNLOAD ATTACHMENTS
# ==============================================================================
elif menu == "📂 View & Download Attachments":
    st.header("📂 Uploaded Receipts & Spare Parts Excel Sheets")
    if not st.session_state.attachments_store:
        st.info(
            "No files attached in this session yet. Attach photos or Excel sheets"
            " when adding Income or Expense entries."
        )
    else:
        for fname, fbytes in st.session_state.attachments_store.items():
            col_a, col_b = st.columns([3, 1])
            col_a.write(f"**{fname}**")
            col_b.download_button(
                label="Download File",
                data=fbytes,
                file_name=fname,
                key=f"dl_{fname}",
            )
            if fname.lower().endswith((".png", ".jpg", ".jpeg")):
                st.image(fbytes, width=300)