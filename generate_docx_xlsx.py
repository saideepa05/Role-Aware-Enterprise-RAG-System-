"""Generate new .docx and expanded .xlsx for the RAG enterprise dataset."""
from pathlib import Path
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment
from docx import Document as DocxDocument
from docx.shared import Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH

DATA_DIR = Path(__file__).parent / "data"


# ── 1. Data Governance Policy .docx ──────────────────────────────────────────

def make_docx():
    doc = DocxDocument()

    def heading(text, level=1):
        p = doc.add_heading(text, level=level)
        return p

    def body(text):
        doc.add_paragraph(text)

    doc.add_heading("DATA GOVERNANCE POLICY — ASDON GROUP", 0)
    doc.add_paragraph("Version 1.4  |  Effective March 2026  |  Owner: Chief Data Officer")
    doc.add_paragraph("Classification: INTERNAL — All Employees")
    doc.add_paragraph("")

    heading("1. Purpose and Scope")
    body(
        "This Data Governance Policy establishes the principles, roles, responsibilities, "
        "and standards that govern how Asdon Group collects, stores, processes, shares, "
        "and retains data across all business functions. It applies to all employees, "
        "contractors, and third-party service providers who access or process Asdon data."
    )
    body(
        "The policy covers all data types including customer data, employee data, financial "
        "records, product telemetry, and internal operational data, regardless of where it "
        "is stored (on-premises, cloud, or third-party SaaS platforms)."
    )

    heading("2. Data Classification Framework")
    body("All data at Asdon is classified into one of four tiers:")
    table = doc.add_table(rows=5, cols=3)
    table.style = "Table Grid"
    headers = ["Tier", "Label", "Description / Examples"]
    rows_data = [
        ["1", "PUBLIC", "Press releases, marketing content, published documentation."],
        ["2", "INTERNAL", "Internal policies, org charts, project plans, meeting notes."],
        ["3", "CONFIDENTIAL", "Financial reports, customer contracts, product roadmaps, salary data."],
        ["4", "RESTRICTED", "Payment card data, health records, authentication credentials, M&A details."],
    ]
    for i, h in enumerate(headers):
        cell = table.rows[0].cells[i]
        cell.text = h
        cell.paragraphs[0].runs[0].bold = True
    for i, row_data in enumerate(rows_data):
        for j, val in enumerate(row_data):
            table.rows[i + 1].cells[j].text = val

    doc.add_paragraph("")
    body(
        "All employees are responsible for correctly classifying data they create or handle. "
        "When in doubt, apply the higher classification tier. Contact the Data Governance team "
        "at data-governance@asdon.com for guidance."
    )

    heading("3. Data Ownership and Stewardship")
    heading("3.1 Data Owners", 2)
    body(
        "Each data domain has a designated Data Owner, typically a senior business leader "
        "responsible for defining data quality standards, access policies, and retention rules "
        "for their domain."
    )
    domains = [
        ("Customer Data", "VP Sales / VP Customer Success"),
        ("Financial Data", "CFO"),
        ("Employee Data", "VP Human Resources"),
        ("Product & Telemetry Data", "VP Product"),
        ("Engineering & Infrastructure Data", "CTO"),
        ("Legal & Compliance Data", "General Counsel"),
    ]
    for domain, owner in domains:
        doc.add_paragraph(f"• {domain}: {owner}", style="List Bullet")

    heading("3.2 Data Stewards", 2)
    body(
        "Data Stewards are operational owners within departments who implement the policies "
        "set by Data Owners. Stewards maintain data dictionaries, monitor data quality, and "
        "act as the first point of contact for data access requests within their domain."
    )

    heading("3.3 Chief Data Officer (CDO)", 2)
    body(
        "The CDO is responsible for the overall Data Governance programme, including policy "
        "maintenance, tooling, training, and audit. The CDO chairs the quarterly Data Governance "
        "Council, which includes all Data Owners."
    )

    heading("4. Data Access Control")
    heading("4.1 Principle of Least Privilege", 2)
    body(
        "All access to data must be granted on a need-to-know basis. Employees should only "
        "have access to the data necessary to perform their role. Broad access grants "
        "('give everyone access to everything') are prohibited."
    )

    heading("4.2 Access Request Process", 2)
    body(
        "To request access to data beyond your current permissions:\n"
        "  1. Submit an Access Request via the IT Service Desk (ServiceNow).\n"
        "  2. Request must include: data domain, specific dataset/system, business justification, "
        "and duration required.\n"
        "  3. Data Owner (or delegate) approves or denies within 5 business days.\n"
        "  4. IT provisions access; request is logged for audit purposes.\n"
        "  5. Access is reviewed quarterly; temporary grants expire automatically."
    )

    heading("4.3 Privileged Access", 2)
    body(
        "Production database access, infrastructure admin rights, and access to Tier 4 "
        "(Restricted) data require additional controls:\n"
        "  • Multi-factor authentication (MFA) at point of access.\n"
        "  • Just-in-time (JIT) provisioning — access granted for specific sessions, not permanently.\n"
        "  • Session recording for all privileged database sessions.\n"
        "  • Dual approval required for emergency access (break-glass procedures)."
    )

    heading("5. Data Quality Standards")
    body(
        "Asdon is committed to maintaining high-quality, trusted data. The following standards "
        "apply to all Tier 2 and above data:"
    )
    standards = [
        ("Accuracy", "Data must reflect reality. Errors must be corrected within 24 hours of discovery."),
        ("Completeness", "Required fields must not be null. Missing values must be flagged for remediation."),
        ("Timeliness", "Data must be available within the agreed SLA for each data product."),
        ("Consistency", "The same fact must not have conflicting values across different systems."),
        ("Uniqueness", "Duplicate records must be identified and resolved; deduplication runs monthly."),
    ]
    for name, desc in standards:
        p = doc.add_paragraph(style="List Bullet")
        run = p.add_run(f"{name}: ")
        run.bold = True
        p.add_run(desc)

    heading("6. Data Retention and Deletion")
    body("Retention schedules by data category:")
    ret_table = doc.add_table(rows=8, cols=3)
    ret_table.style = "Table Grid"
    ret_headers = ["Data Category", "Retention Period", "Disposal Method"]
    ret_rows = [
        ["Customer transaction records", "7 years", "Secure deletion; audit log retained"],
        ["Customer personal data (inactive accounts)", "3 years after last activity", "Anonymisation or deletion"],
        ["Employee records", "7 years after termination", "Secure deletion"],
        ["Financial records", "10 years", "Archive to cold storage; then secure deletion"],
        ["Application/server logs", "90 days hot; 12 months cold (S3 Glacier)", "Automatic expiry"],
        ["Security incident records", "5 years", "Archive; not deleted"],
        ["Marketing contact data", "3 years or until opt-out", "Deletion on opt-out within 30 days"],
    ]
    for i, h in enumerate(ret_headers):
        cell = ret_table.rows[0].cells[i]
        cell.text = h
        cell.paragraphs[0].runs[0].bold = True
    for i, row_data in enumerate(ret_rows):
        for j, val in enumerate(row_data):
            ret_table.rows[i + 1].cells[j].text = val

    doc.add_paragraph("")
    body(
        "Deletion of data prior to the retention period requires written approval from the "
        "relevant Data Owner and the CDO. Legal hold overrides all retention schedules — "
        "data subject to legal hold must not be deleted under any circumstances."
    )

    heading("7. Data Transfer and Third-Party Sharing")
    body(
        "Personal data or Confidential data may only be shared with third parties under the "
        "following conditions:\n"
        "  • A signed Data Processing Agreement (DPA) is in place.\n"
        "  • The transfer is covered by an approved legal mechanism (e.g., Standard Contractual "
        "Clauses for cross-border EU data transfers).\n"
        "  • The third party has completed Asdon's vendor security assessment.\n"
        "  • The transfer is logged in the third-party data register maintained by Legal."
    )
    body(
        "Employees must not share Restricted or Confidential data via personal email, "
        "personal cloud storage, or messaging apps. Approved channels: Asdon email, "
        "SharePoint, or the secure file transfer portal."
    )

    heading("8. Data Incident Response")
    body(
        "A data incident is any actual or suspected unauthorised access, disclosure, alteration, "
        "or destruction of Asdon data."
    )
    body(
        "Reporting: Any employee who suspects a data incident must report it to the Security "
        "team within 1 hour of discovery via security@asdon.com or the #security-incidents Slack "
        "channel. Do not investigate independently — report immediately."
    )
    body(
        "Response SLAs:\n"
        "  • Tier 4 (Restricted) data breach: Incident commander assigned within 30 minutes. "
        "Regulatory notification (GDPR: 72 hours) managed by Legal.\n"
        "  • Tier 3 (Confidential): Incident team assembled within 2 hours.\n"
        "  • Tier 1–2: Reviewed within 24 hours."
    )
    body(
        "Post-Incident: All incidents require a written post-mortem within 10 business days. "
        "Post-mortems are stored in the security incident register and reviewed at the quarterly "
        "Data Governance Council."
    )

    heading("9. Training and Awareness")
    body(
        "All employees must complete Data Governance Foundations training within 30 days of "
        "joining and annually thereafter. Employees handling Restricted data must complete "
        "additional role-specific training. Training completion is tracked in Workday."
    )
    body(
        "The Data Governance team publishes a monthly newsletter with policy updates, "
        "common mistakes, and best practice tips. Subscription is mandatory for all managers."
    )

    heading("10. Policy Compliance and Audit")
    body(
        "Compliance with this policy is monitored through:\n"
        "  • Quarterly automated scans (data classification, access rights, encryption).\n"
        "  • Annual internal audit by the Risk & Compliance team.\n"
        "  • External audits as required (SOC2, ISO 27001, GDPR DPA reviews)."
    )
    body(
        "Violations of this policy are subject to disciplinary action under the HR Disciplinary "
        "Policy, up to and including termination. Serious violations (e.g., deliberate data "
        "exfiltration) will be reported to law enforcement."
    )

    doc.add_paragraph("")
    doc.add_paragraph("─" * 60)
    doc.add_paragraph("Revision History")
    doc.add_paragraph("v1.0 – Sep 2024 – Initial policy")
    doc.add_paragraph("v1.1 – Dec 2024 – Retention schedules updated; Section 7 expanded")
    doc.add_paragraph("v1.2 – Mar 2025 – Data classification tiers revised; JIT access added")
    doc.add_paragraph("v1.3 – Sep 2025 – Section 8 incident SLAs tightened; training frequency updated")
    doc.add_paragraph("v1.4 – Mar 2026 – Section 4.3 privileged access controls; audit log policy added")
    doc.add_paragraph("")
    doc.add_paragraph("Questions: data-governance@asdon.com | CDO Office")

    out = DATA_DIR / "data_governance_policy.docx"
    doc.save(str(out))
    print(f"Saved {out}")


# ── 2. Expanded budget_forecast.xlsx ─────────────────────────────────────────

def make_xlsx():
    wb = openpyxl.Workbook()
    ws1 = wb.active
    ws1.title = "Q4 Budget Forecast"
    ws2 = wb.create_sheet("Headcount Plan")
    ws3 = wb.create_sheet("Risk Register")
    ws4 = wb.create_sheet("FY27 Budget Targets")

    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="1F4E79")

    def style_header(ws, row, cols):
        for col in range(1, cols + 1):
            cell = ws.cell(row=row, column=col)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center")

    # ── Sheet 1: Q4 Budget Forecast ──────────────────────────────────────────
    ws1.append(["Department", "Category", "Q4 Budget ($)", "Q4 Forecast ($)", "Variance ($)", "Variance %", "Owner", "Notes"])
    style_header(ws1, 1, 8)

    q4_rows = [
        ("Sales", "Enterprise deals", 5500000, 5800000, 300000, 5.5, "VP Sales", "3 large deals expected to close before Dec 31"),
        ("Sales", "SMB deals", 1500000, 1420000, -80000, -5.3, "VP Sales", "APAC slower than expected in Oct"),
        ("Sales", "Renewals", 3000000, 3100000, 100000, 3.3, "VP Sales", "Strong renewal pipeline; churn low"),
        ("Sales", "New logos", 1300000, 1100000, -200000, -15.4, "VP Sales", "Two deals slipped to Q1 FY27"),
        ("Sales", "Channel partners", 950000, 980000, 30000, 3.2, "VP Sales", "Partner-sourced pipeline performing"),
        ("Sales", "Professional services", 700000, 720000, 20000, 2.9, "VP Sales", "4 active implementations in Q4"),
        ("Sales", "Upsell / expansion", 1700000, 1850000, 150000, 8.8, "VP Sales", "Expansion motion working well"),
        ("Sales", "Trial conversions", 450000, 410000, -40000, -8.9, "VP Sales", "Trial conversion rate dipped in Nov"),
        ("Sales", "Government sector", 1100000, 1250000, 150000, 13.6, "VP Sales", "Unexpected Q4 federal contract"),
        ("Sales", "Healthcare vertical", 1000000, 1050000, 50000, 5.0, "VP Sales", "Healthcare pipeline strong"),
        ("Engineering", "Infrastructure", 0, -850000, -850000, 0, "CTO", "Post-Atlas steady state; lower than H1"),
        ("Engineering", "R&D", 0, -920000, -920000, 0, "CTO", "AI R&D continues; Series B funded"),
        ("Engineering", "Cloud", 0, -210000, -210000, 0, "CTO", "Reserved instances expire Q1"),
        ("Engineering", "Security", 0, -195000, -195000, 0, "CTO", "Series B security hardening"),
        ("Engineering", "DevOps tooling", 0, -125000, -125000, 0, "CTO", "GitOps and observability tooling"),
        ("Engineering", "Data engineering", 0, -265000, -265000, 0, "CTO", "Real-time pipeline maintenance"),
        ("Engineering", "QA & testing", 0, -155000, -155000, 0, "CTO", "Regression suite expansion"),
        ("Engineering", "Platform engineering", 0, -415000, -415000, 0, "CTO", "Platform v2 development starts Q4"),
        ("Engineering", "Mobile", 0, -255000, -255000, 0, "CTO", "Mobile roadmap Q4 features"),
        ("Engineering", "Reliability", 0, -205000, -205000, 0, "CTO", "SRE team fully staffed"),
        ("Finance", "Operations", 0, -465000, -465000, 0, "CFO", "ERP + payroll + AP processing"),
        ("Finance", "FP&A", 0, -180000, -180000, 0, "CFO", "FY27 budget planning; Series B close"),
        ("Finance", "Audit & compliance", 0, -95000, -95000, 0, "CFO", "Year-end audit preparation"),
        ("Finance", "Treasury", 0, -55000, -55000, 0, "CFO", "FX hedging; Series B cash management"),
        ("Finance", "Tax", 0, -110000, -110000, 0, "CFO", "Year-end tax provision"),
        ("HR", "Recruitment", 0, -340000, -340000, 0, "VP HR", "Q4 hiring push; 15 open roles"),
        ("HR", "Benefits", 0, -780000, -780000, 0, "VP HR", "Health plan renewal effective Jan"),
        ("HR", "L&D", 0, -115000, -115000, 0, "VP HR", "Year-end training completions"),
        ("HR", "Payroll ops", 0, -62000, -62000, 0, "VP HR", "Payroll stable"),
        ("HR", "DEI programmes", 0, -78000, -78000, 0, "VP HR", "Year-end DEI targets review"),
        ("Marketing", "Digital campaigns", 1800000, 1920000, 120000, 6.7, "VP Marketing", "Q4 campaign outperforming"),
        ("Marketing", "Events", 0, -95000, -95000, 0, "VP Marketing", "Series B announcement event"),
        ("Marketing", "Content & brand", 0, -138000, -138000, 0, "VP Marketing", "Q4 content sprint"),
        ("Marketing", "PR", 0, -98000, -98000, 0, "VP Marketing", "Series B PR campaign"),
        ("Marketing", "Analyst relations", 0, -102000, -102000, 0, "VP Marketing", "Gartner MQ follow-up"),
        ("Marketing", "Demand generation", 0, -375000, -375000, 0, "VP Marketing", "Year-end pipeline push"),
        ("Legal", "Outside counsel", 0, -310000, -310000, 0, "General Counsel", "Series B close legal work"),
        ("Legal", "Compliance", 0, -118000, -118000, 0, "General Counsel", "Year-end compliance filings"),
        ("Legal", "IP & patents", 0, -78000, -78000, 0, "General Counsel", "Patent filings Q4"),
        ("Legal", "Employment law", 0, -88000, -88000, 0, "General Counsel", "Contractor IP assignments (Series B req)"),
        ("IT", "SaaS licences", 0, -390000, -390000, 0, "CTO", "Annual renewals in Q4"),
        ("IT", "Hardware", 0, -225000, -225000, 0, "CTO", "15 new hires; conference room upgrades"),
        ("IT", "Cybersecurity", 0, -228000, -228000, 0, "CTO", "ZTNA full rollout; EDR expansion"),
        ("IT", "Identity & access", 0, -135000, -135000, 0, "CTO", "PAM rollout completion"),
        ("IT", "Backup & DR", 0, -120000, -120000, 0, "CTO", "Annual DR test; RTO improvement project"),
        ("Operations", "Facilities", 0, -490000, -490000, 0, "COO", "HQ + Singapore leases"),
        ("Operations", "Travel & expenses", 0, -245000, -245000, 0, "COO", "Series B roadshow + year-end events"),
        ("Operations", "Insurance", 0, -245000, -245000, 0, "COO", "Annual renewal"),
        ("Customer Success", "CSM headcount", 0, -620000, -620000, 0, "VP CS", "12 CSMs; VP CS now onboard"),
        ("Customer Success", "Onboarding", 0, -148000, -148000, 0, "VP CS", "35 customers onboarding in Q4"),
        ("Customer Success", "Support tooling", 0, -68000, -68000, 0, "VP CS", "AI ticket routing live"),
        ("Product", "Product management", 0, -495000, -495000, 0, "VP Product", "6 PMs + VP Product"),
        ("Product", "UX & design", 0, -295000, -295000, 0, "VP Product", "3 designers; Q1 launch prep"),
        ("Product", "Analytics", 0, -122000, -122000, 0, "VP Product", "Analytics maturity programme"),
        ("Research", "Applied ML", 0, -485000, -485000, 0, "CTO", "Series B funds expanded ML team"),
        ("Research", "Data science", 0, -258000, -258000, 0, "CTO", "Churn and LTV models"),
        ("Research", "NLP research", 0, -295000, -295000, 0, "CTO", "Vertical LLM fine-tuning"),
        ("Executive", "Leadership", 0, -560000, -560000, 0, "CEO", "C-suite Q4 salaries"),
        ("Executive", "Board & governance", 0, -118000, -118000, 0, "CEO", "Board meeting + Series B advisory"),
        ("Executive", "Strategic initiatives", 0, -328000, -328000, 0, "CEO", "Series B close + M&A pipeline"),
        ("Executive", "Investor relations", 0, -158000, -158000, 0, "CFO", "Series B close communications"),
        ("Sales", "Mid-market", 2300000, 2450000, 150000, 6.5, "VP Sales", "EU mid-market strongest quarter"),
        ("Sales", "Strategic accounts", 3200000, 3350000, 150000, 4.7, "VP Sales", "Two strategic accounts expanded"),
        ("Sales", "Fintech vertical", 850000, 920000, 70000, 8.2, "VP Sales", "Fintech Q4 push"),
        ("Sales", "Retail vertical", 640000, 680000, 40000, 6.3, "VP Sales", "Retail analytics GA driving sales"),
        ("Sales", "Education vertical", 560000, 510000, -50000, -8.9, "VP Sales", "Education budget freeze at two targets"),
        ("Sales", "Nonprofit vertical", 320000, 345000, 25000, 7.8, "VP Sales", "Nonprofit tier growing"),
        ("Marketing", "Partner marketing", 0, -138000, -138000, 0, "VP Marketing", "Year-end partner co-marketing"),
        ("Marketing", "Social media", 0, -82000, -82000, 0, "VP Marketing", "Q4 brand push"),
        ("IT", "Collaboration tools", 0, -152000, -152000, 0, "CTO", "Annual Slack/Zoom renewals"),
        ("IT", "Data management", 0, -128000, -128000, 0, "CTO", "Data quality tooling"),
        ("Operations", "Sustainability", 0, -62000, -62000, 0, "COO", "Carbon offset purchase FY26"),
        ("HR", "Compensation & benefits ops", 0, -88000, -88000, 0, "VP HR", "Annual merit review admin"),
        ("HR", "Workforce planning", 0, -82000, -82000, 0, "VP HR", "FY27 headcount model finalised"),
        ("Customer Success", "Renewals ops", 0, -95000, -95000, 0, "VP CS", "Year-end renewal push"),
        ("Customer Success", "Community", 0, -68000, -68000, 0, "VP CS", "Community platform annual renewal"),
        ("Customer Success", "Training & enablement", 0, -105000, -105000, 0, "VP CS", "Customer cert programme expansion"),
        ("Research", "Computer vision", 0, -255000, -255000, 0, "CTO", "OCR model v2 development"),
        ("Research", "Infrastructure research", 0, -188000, -188000, 0, "CTO", "Edge inference production prep"),
        ("Engineering", "API platform", 0, -315000, -315000, 0, "CTO", "Public API v2 GA; partner onboarding"),
        ("Finance", "Risk management", 0, -82000, -82000, 0, "CFO", "Year-end risk register review"),
        ("Finance", "Accounts receivable", 0, -52000, -52000, 0, "CFO", "DSO target 30 days by year-end"),
        ("Legal", "Data privacy", 0, -98000, -98000, 0, "General Counsel", "LATAM data residency compliance"),
        ("Legal", "Vendor contracts", 0, -72000, -72000, 0, "General Counsel", "Year-end vendor renewals"),
        ("Operations", "Fleet & assets", 0, -55000, -55000, 0, "COO", "Asset audit and disposal"),
        ("Operations", "Logistics", 0, -82000, -82000, 0, "COO", "LATAM office setup logistics"),
        ("Product", "Mobile product", 0, -188000, -188000, 0, "VP Product", "Mobile Q1 features in dev"),
        ("Product", "Growth product", 0, -228000, -228000, 0, "VP Product", "Onboarding flow redesign"),
        ("Executive", "Communications", 0, -95000, -95000, 0, "CEO", "Q4 all-hands; Series B announcement"),
        ("IT", "Support", 0, -122000, -122000, 0, "CTO", "Helpdesk; holiday coverage plan"),
        ("IT", "Networking", 0, -92000, -92000, 0, "CTO", "LATAM office network setup"),
        ("HR", "Employee relations", 0, -58000, -58000, 0, "VP HR", "Year-end ER reviews"),
        ("HR", "HR systems", 0, -132000, -132000, 0, "VP HR", "Workday Q4 licence + support"),
    ]
    for r in q4_rows:
        ws1.append(r)

    # ── Sheet 2: Headcount Plan ───────────────────────────────────────────────
    ws2.append(["Department", "Role", "Level", "Status", "Target Start", "Annual Cost ($)", "Headcount Type", "Hiring Manager", "Notes"])
    style_header(ws2, 1, 9)

    hc_rows = [
        ("Engineering", "Senior ML Engineer", "IC5", "Filled", "2026-07-01", 185000, "FTE", "CTO", "AI prototype team"),
        ("Engineering", "Staff ML Engineer", "IC6", "Filled", "2026-07-15", 210000, "FTE", "CTO", "Model infrastructure"),
        ("Engineering", "VP Platform Engineering", "VP", "Filled", "2026-09-01", 265000, "FTE", "CTO", "New hire Sept 2026"),
        ("Engineering", "Senior SRE", "IC4", "Filled", "2026-04-01", 165000, "FTE", "VP Eng", "SRE team formation"),
        ("Engineering", "Data Engineer", "IC3", "Filled", "2026-03-15", 145000, "FTE", "VP Eng", "Snowflake migration"),
        ("Engineering", "Backend Engineer", "IC3", "Filled", "2026-05-01", 142000, "FTE", "VP Eng", "API platform v2"),
        ("Engineering", "Backend Engineer", "IC3", "Filled", "2026-06-01", 142000, "FTE", "VP Eng", "Core platform"),
        ("Engineering", "Frontend Engineer", "IC3", "Filled", "2026-06-15", 138000, "FTE", "VP Eng", "Design system v2"),
        ("Engineering", "QA Engineer", "IC2", "Filled", "2026-05-15", 118000, "FTE", "VP Eng", "Test automation"),
        ("Engineering", "Security Engineer", "IC4", "Filled", "2026-07-01", 168000, "FTE", "CTO", "Zero-trust programme"),
        ("Engineering", "Mobile Engineer (iOS)", "IC3", "Filled", "2026-04-15", 148000, "FTE", "VP Eng", "Mobile app v2"),
        ("Engineering", "Mobile Engineer (Android)", "IC3", "Filled", "2026-05-01", 148000, "FTE", "VP Eng", "Mobile app v2"),
        ("Engineering", "Senior Backend Engineer", "IC4", "Open", "2026-11-01", 172000, "FTE", "VP Eng", "Q4 headcount"),
        ("Engineering", "Platform Engineer", "IC3", "Open", "2026-11-15", 148000, "FTE", "VP Platform", "Platform v2 team"),
        ("Engineering", "ML Infrastructure Engineer", "IC4", "Open", "2026-12-01", 175000, "FTE", "CTO", "Series B expansion"),
        ("Sales", "Enterprise AE (NA)", "IC4", "Filled", "2026-03-01", 155000, "FTE", "VP Sales", "OTE $310K"),
        ("Sales", "Enterprise AE (EU)", "IC4", "Filled", "2026-04-01", 148000, "FTE", "VP Sales", "OTE $296K; based London"),
        ("Sales", "Mid-Market AE (EU)", "IC3", "Filled", "2026-04-15", 125000, "FTE", "VP Sales", "OTE $250K; based Berlin"),
        ("Sales", "Mid-Market AE (EU)", "IC3", "Filled", "2026-05-01", 125000, "FTE", "VP Sales", "OTE $250K; based Paris"),
        ("Sales", "SDR (NA)", "IC2", "Filled", "2026-03-15", 88000, "FTE", "VP Sales", "OTE $130K"),
        ("Sales", "SDR (NA)", "IC2", "Filled", "2026-05-01", 88000, "FTE", "VP Sales", "OTE $130K"),
        ("Sales", "SDR (EU)", "IC2", "Filled", "2026-06-01", 82000, "FTE", "VP Sales", "OTE $124K; based London"),
        ("Sales", "Solutions Engineer", "IC3", "Filled", "2026-04-01", 145000, "FTE", "VP Sales", "Pre-sales support"),
        ("Sales", "Channel Sales Manager", "IC4", "Filled", "2026-05-15", 142000, "FTE", "VP Sales", "OTE $220K"),
        ("Sales", "Enterprise AE (APAC)", "IC4", "Open", "2026-11-01", 152000, "FTE", "VP Sales", "Singapore based"),
        ("Sales", "SMB AE (APAC)", "IC3", "Open", "2026-12-01", 118000, "FTE", "VP Sales", "Singapore based"),
        ("Customer Success", "Senior CSM", "IC4", "Filled", "2026-04-01", 132000, "FTE", "VP CS", "Enterprise segment"),
        ("Customer Success", "Senior CSM", "IC4", "Filled", "2026-05-01", 132000, "FTE", "VP CS", "Enterprise segment"),
        ("Customer Success", "CSM", "IC3", "Filled", "2026-03-15", 112000, "FTE", "VP CS", "Mid-market"),
        ("Customer Success", "CSM", "IC3", "Filled", "2026-05-15", 112000, "FTE", "VP CS", "Mid-market"),
        ("Customer Success", "VP Customer Success", "VP", "Filled", "2026-09-01", 245000, "FTE", "CEO", "New function leader"),
        ("Customer Success", "Onboarding Specialist", "IC2", "Filled", "2026-06-01", 92000, "FTE", "VP CS", "Implementation support"),
        ("Customer Success", "CSM (APAC)", "IC3", "Open", "2026-11-01", 108000, "FTE", "VP CS", "Singapore office"),
        ("Product", "Head of Product", "Director", "Filled", "2026-04-01", 215000, "FTE", "CEO", "Promoted from PM5"),
        ("Product", "Senior PM", "IC4", "Filled", "2026-04-15", 168000, "FTE", "VP Product", "AI/ML product squad"),
        ("Product", "PM", "IC3", "Filled", "2026-05-01", 148000, "FTE", "VP Product", "Mobile squad"),
        ("Product", "PM", "IC3", "Filled", "2026-06-15", 148000, "FTE", "VP Product", "Growth squad"),
        ("Product", "Senior Designer", "IC4", "Filled", "2026-05-15", 152000, "FTE", "VP Product", "Design system lead"),
        ("Product", "UX Researcher", "IC3", "Filled", "2026-06-01", 132000, "FTE", "VP Product", "Qual research"),
        ("Product", "PM (Platform)", "IC3", "Open", "2026-11-15", 148000, "FTE", "VP Product", "Platform squad"),
        ("Marketing", "VP Marketing", "VP", "Filled", "2026-03-01", 235000, "FTE", "CEO", "New hire Q1"),
        ("Marketing", "Product Marketing Manager", "IC3", "Filled", "2026-04-01", 128000, "FTE", "VP Marketing", "AI features launch"),
        ("Marketing", "Content Marketing Manager", "IC3", "Filled", "2026-05-01", 118000, "FTE", "VP Marketing", "Thought leadership"),
        ("Marketing", "Demand Gen Manager", "IC4", "Filled", "2026-04-15", 142000, "FTE", "VP Marketing", "Paid + SEO"),
        ("Marketing", "Marketing Analyst", "IC2", "Filled", "2026-06-01", 98000, "FTE", "VP Marketing", "Attribution modelling"),
        ("Marketing", "Events Manager", "IC3", "Open", "2026-11-01", 118000, "FTE", "VP Marketing", "Q4 events and Series B"),
        ("HR", "HRBP (Engineering)", "IC4", "Filled", "2026-04-01", 138000, "FTE", "VP HR", "Engineering partner"),
        ("HR", "HRBP (GTM)", "IC4", "Filled", "2026-05-01", 138000, "FTE", "VP HR", "Sales and CS partner"),
        ("HR", "Recruiter (Tech)", "IC3", "Filled", "2026-03-15", 112000, "FTE", "VP HR", "Engineering hiring"),
        ("HR", "Recruiter (GTM)", "IC3", "Filled", "2026-05-15", 108000, "FTE", "VP HR", "Sales and CS hiring"),
        ("HR", "HR Coordinator", "IC2", "Filled", "2026-06-01", 82000, "FTE", "VP HR", "Admin and onboarding"),
        ("Finance", "Senior Financial Analyst", "IC4", "Filled", "2026-04-01", 145000, "FTE", "CFO", "FP&A"),
        ("Finance", "Controller", "Director", "Filled", "2026-05-01", 195000, "FTE", "CFO", "Financial reporting"),
        ("Finance", "Revenue Accountant", "IC3", "Filled", "2026-06-01", 122000, "FTE", "CFO", "ASC 606 compliance"),
        ("Finance", "AP/AR Specialist", "IC2", "Filled", "2026-06-15", 88000, "FTE", "CFO", "AP automation project"),
        ("Finance", "Tax Manager", "IC4", "Open", "2026-11-01", 158000, "FTE", "CFO", "Year-end; R&D credits"),
        ("Legal", "Senior Counsel", "IC5", "Filled", "2026-05-01", 215000, "FTE", "GC", "Commercial contracts"),
        ("Legal", "Privacy Counsel", "IC4", "Filled", "2026-06-01", 188000, "FTE", "GC", "GDPR / CCPA"),
        ("Legal", "Paralegal", "IC2", "Filled", "2026-06-15", 88000, "FTE", "GC", "Contract operations"),
        ("Research", "Research Scientist (NLP)", "IC5", "Filled", "2026-04-01", 225000, "FTE", "CTO", "LLM research"),
        ("Research", "Research Engineer", "IC4", "Filled", "2026-05-01", 195000, "FTE", "CTO", "ML infrastructure"),
        ("Research", "Research Scientist (CV)", "IC4", "Filled", "2026-06-01", 205000, "FTE", "CTO", "Document AI"),
        ("Research", "Research Scientist", "IC4", "Open", "2026-11-01", 210000, "FTE", "CTO", "Series B expansion"),
        ("Operations", "COO", "C-Suite", "Filled", "2026-01-01", 320000, "FTE", "CEO", "Existing headcount"),
        ("Operations", "Office Manager (Singapore)", "IC2", "Filled", "2026-07-01", 78000, "FTE", "COO", "Singapore office"),
        ("Operations", "EA to CEO", "IC3", "Filled", "2026-03-01", 95000, "FTE", "CEO", "Executive support"),
        ("IT", "IT Manager", "IC4", "Filled", "2026-01-01", 148000, "FTE", "CTO", "Existing headcount"),
        ("IT", "IT Support Specialist", "IC2", "Filled", "2026-04-01", 85000, "FTE", "IT Manager", "Helpdesk"),
        ("IT", "Cloud Infrastructure Engineer", "IC4", "Filled", "2026-05-01", 162000, "FTE", "CTO", "AWS platform"),
        ("IT", "Security Analyst", "IC3", "Filled", "2026-06-01", 138000, "FTE", "CTO", "SOC monitoring"),
        ("IT", "IT Support Specialist", "IC2", "Open", "2026-12-01", 85000, "FTE", "IT Manager", "Singapore support"),
    ]
    for r in hc_rows:
        ws2.append(r)

    # ── Sheet 3: Risk Register ────────────────────────────────────────────────
    ws3.append(["Risk ID", "Category", "Risk Description", "Likelihood (1-5)", "Impact (1-5)", "Risk Score", "Owner", "Mitigation", "Status", "Last Reviewed"])
    style_header(ws3, 1, 10)

    risk_rows = [
        ("R-001", "Strategic", "Series B does not close by Oct 31; cash runway extends to 14 months at current burn", 2, 5, 10, "CFO", "Alternative investors identified; bridge loan facility pre-negotiated", "Monitored", "2026-09-30"),
        ("R-002", "Strategic", "Key customer concentration: top 5 customers = 28% ARR; loss of one would materially impact revenue", 3, 4, 12, "VP Sales", "Diversification plan: no single customer >8% ARR by FY27", "Active", "2026-09-30"),
        ("R-003", "Operational", "Engineering talent attrition: loss of key ML engineers would delay AI roadmap by 6+ months", 3, 5, 15, "CTO", "Retention bonus programme; equity refresh; below-market attrition at 3.8%", "Monitored", "2026-09-30"),
        ("R-004", "Technology", "FAISS vector store reaches capacity limit before migration to managed solution completed", 2, 3, 6, "CTO", "Migration to Pinecone planned for Q1 FY27; FAISS monitoring in place", "Open", "2026-09-15"),
        ("R-005", "Compliance", "GDPR cross-border data transfer mechanism (SCCs) invalidated by new EU ruling", 2, 4, 8, "GC", "Privacy counsel monitoring regulatory developments; alternative mechanisms prepared", "Monitored", "2026-09-30"),
        ("R-006", "Financial", "Engineering spend exceeds FY26 cap ($7M); Series B investors flag burn rate", 3, 3, 9, "CFO", "Monthly spend reviews; CEO approval required for overruns >5%", "Active", "2026-09-30"),
        ("R-007", "Security", "Ransomware attack on prod-db-primary; backup restoration required", 2, 5, 10, "CTO", "Air-gapped backups; DR test passed Oct 2026; RTO <48h; cyber insurance", "Monitored", "2026-09-30"),
        ("R-008", "Operational", "Stripe API dependency: outage causes payment failure for >2 hours; SLA breach", 3, 4, 12, "CTO", "Multi-PSP fallback to Adyen in development; executive notification SLA in place", "Active", "2026-09-30"),
        ("R-009", "Strategic", "Competitor (incumbent) matches AI features by Q2 FY27; reduces differentiation", 4, 3, 12, "CEO", "Accelerate AI roadmap; enterprise moat through data; vertical specialisation", "Active", "2026-09-30"),
        ("R-010", "Legal", "IP ownership dispute: contractor IP assignment agreements incomplete at Series B close", 3, 4, 12, "GC", "8 contractors identified; outreach in progress; deadline Oct 31", "Active", "2026-10-01"),
        ("R-011", "People", "Key exec departure (C-suite) during Series B process disrupts investor confidence", 2, 5, 10, "CEO", "Retention packages in place for all C-suite; Series B close expected Oct 31", "Monitored", "2026-09-30"),
        ("R-012", "Technology", "LLM inference costs scale non-linearly with product growth; margin compression", 3, 3, 9, "CTO", "Model distillation programme; inference cost tracking added to P&L", "Open", "2026-09-15"),
        ("R-013", "Compliance", "PCI-DSS re-audit following April 2026 incident flags additional control gaps", 2, 4, 8, "CTO", "Remediation complete; payment-service v2.3.2 validated; compliance report filed", "Closed", "2026-07-01"),
        ("R-014", "Operational", "Singapore office operational disruption: VPN certificate expiry recurrence", 2, 2, 4, "CTO", "Automated cert monitoring implemented; 30/7-day alerts; resolved Aug 2026", "Closed", "2026-09-01"),
        ("R-015", "Financial", "FX volatility: significant EUR/GBP exposure from EU revenue; unhedged portion", 3, 3, 9, "CFO", "50% of EUR exposure hedged via forward contracts; reviewed quarterly", "Monitored", "2026-09-30"),
        ("R-016", "Strategic", "LATAM expansion slower than projected: Colombia and Chile deals delayed to FY27", 3, 2, 6, "VP Sales", "LATAM sales headcount maintained; pipeline rebuilt; Mexico upsell on track", "Active", "2026-09-30"),
        ("R-017", "Technology", "prod-db-primary disk utilisation recurrence after June 2026 incident", 2, 3, 6, "CTO", "Automated archival policy implemented; disk monitoring with 80% alert threshold", "Closed", "2026-09-01"),
        ("R-018", "People", "Unconscious bias in promotion process leading to DEI metric deterioration", 2, 3, 6, "VP HR", "Mandatory UB training Q3; promotion calibration with DEI lens", "Active", "2026-09-30"),
        ("R-019", "Compliance", "CCPA amendment effective Jan 2027 requires additional data deletion workflows", 2, 3, 6, "GC", "Gap analysis complete; engineering sprint planned Q1 FY27", "Open", "2026-09-15"),
        ("R-020", "Operational", "Third-party SaaS vendor (Workday/Salesforce) outage affecting business operations", 2, 3, 6, "COO", "Critical process continuity plans documented; alternative workflows identified", "Monitored", "2026-09-30"),
        ("R-021", "Security", "AI model inversion attack: adversary extracts training data via model API", 2, 4, 8, "CTO", "Rate limiting; output filtering; differential privacy research underway", "Open", "2026-09-15"),
        ("R-022", "Financial", "Customer churn spike in Q1 FY27 following price increase announcement", 3, 4, 12, "VP CS", "Price increase comms strategy; grandfathering for long-term customers", "Active", "2026-09-30"),
        ("R-023", "Strategic", "Gartner MQ placement lower than expected; sales cycle lengthens for enterprise deals", 2, 3, 6, "CEO", "Analyst briefing programme intensified; customer reference programme expanded", "Monitored", "2026-09-30"),
        ("R-024", "Technology", "API v1 sunset before all partners migrated; partner churn risk", 2, 3, 6, "CTO", "4 partners still on v1; migration support provided; sunset extended 30 days", "Active", "2026-09-30"),
        ("R-025", "Operational", "Data pipeline schema migration mismatch (repeat of Aug 2026 incident)", 3, 2, 6, "CTO", "DBA review required for all production schema changes; automated schema validation added", "Closed", "2026-09-01"),
    ]
    for r in risk_rows:
        ws3.append(r)

    # ── Sheet 4: FY27 Budget Targets ──────────────────────────────────────────
    ws4.append(["Department", "FY26 Actuals ($)", "FY27 Budget ($)", "YoY Change ($)", "YoY Change %", "Key Assumptions", "Owner"])
    style_header(ws4, 1, 7)

    fy27_rows = [
        ("Sales – Revenue", 32000000, 52000000, 20000000, 62.5, "Series B funds growth; 3 new verticals; LATAM expansion", "CFO / VP Sales"),
        ("Engineering – OpEx", -7200000, -8500000, -1300000, 18.1, "AI team expansion; platform v2; steady-state post-Atlas", "CFO / CTO"),
        ("Sales – OpEx", -4800000, -7200000, -2400000, 50.0, "Headcount doubles to 48 AEs; APAC expansion", "CFO / VP Sales"),
        ("Marketing – Revenue", 5200000, 7800000, 2600000, 50.0, "Brand awareness spend; demand gen scales with sales", "CFO / VP Marketing"),
        ("Marketing – OpEx", -2800000, -4200000, -1400000, 50.0, "Headcount and programme spend proportional to revenue", "CFO / VP Marketing"),
        ("Customer Success – OpEx", -2400000, -3600000, -1200000, 50.0, "CS scales to 18 CSMs; 250+ customer accounts", "CFO / VP CS"),
        ("HR – OpEx", -2200000, -3000000, -800000, 36.4, "HR scales with headcount growth from 187 to 250+", "CFO / VP HR"),
        ("Finance – OpEx", -1100000, -1450000, -350000, 31.8, "Controller, tax manager additions; Series B compliance", "CFO"),
        ("Legal – OpEx", -900000, -1200000, -300000, 33.3, "Additional counsel; LATAM compliance; ongoing M&A advisory", "CFO / GC"),
        ("IT – OpEx", -1700000, -2200000, -500000, 29.4, "Headcount + SaaS scales with employee count", "CFO / CTO"),
        ("Operations – OpEx", -1600000, -2100000, -500000, 31.3, "LATAM office; Singapore fully operational", "CFO / COO"),
        ("Research – OpEx", -1500000, -2500000, -1000000, 66.7, "Series B funds ML team expansion; compute costs", "CFO / CTO"),
        ("Product – OpEx", -1600000, -2200000, -600000, 37.5, "PM team grows to 8; design and research expansion", "CFO / VP Product"),
        ("Executive – OpEx", -1500000, -1800000, -300000, 20.0, "C-suite compensation; board; Series B-related advisory", "CFO / CEO"),
        ("Total Revenue (Net)", 37200000, 59800000, 22600000, 60.8, "ARR growth from $32M to $52M; services revenue included", "CFO"),
        ("Total OpEx", -29300000, -39950000, -10650000, 36.4, "Headcount from 187 to 255+; efficiency gains post-Atlas", "CFO"),
        ("EBITDA", 7900000, 19850000, 11950000, 151.3, "Scale effects; engineering cost normalisation", "CFO"),
        ("EBITDA Margin %", 21.2, 33.2, 12.0, 56.6, "Target: industry SaaS median by Q4 FY27", "CFO"),
        ("Gross Margin %", 72.0, 76.0, 4.0, 5.6, "Infrastructure cost reduction; pricing power", "CFO"),
        ("Net New ARR", 18000000, 26000000, 8000000, 44.4, "New logo + expansion; churn held below 5%", "CFO / VP Sales"),
        ("Headcount (end of year)", 187, 258, 71, 38.0, "Series B hiring plan approved by board", "CFO / VP HR"),
        ("Avg Revenue per Employee ($)", 199000, 232000, 33000, 16.6, "Revenue efficiency improving as team scales", "CFO"),
        ("Customer Accounts", 145, 215, 70, 48.3, "New logo target 80; net revenue retention >110%", "CFO / VP CS"),
        ("NRR (Net Revenue Retention %)", 112, 115, 3, 2.7, "Expansion motion maturing; churn suppressed", "CFO / VP CS"),
    ]
    for r in fy27_rows:
        ws4.append(r)

    # Column widths
    for ws in [ws1, ws2, ws3, ws4]:
        for col in ws.columns:
            max_len = max(len(str(cell.value or "")) for cell in col)
            ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 50)

    out = DATA_DIR / "budget_forecast.xlsx"
    wb.save(str(out))
    print(f"Saved {out}")


if __name__ == "__main__":
    make_docx()
    make_xlsx()
    print("Done.")
