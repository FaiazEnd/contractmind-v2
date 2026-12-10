"""A fictional four-document deal used to demonstrate the Deal Map.

Northwind Health Inc. (Customer) buys a managed analytics platform from Apex Cloud
Systems LLC (Provider). The documents refer to each other, override each other on
named points, and disagree on others, which is how real deal suites look. All names
are fictional.
"""
from __future__ import annotations

DEAL_TITLE = "Northwind Health x Apex Cloud: Analytics Platform Deal"

DEAL_DOCUMENTS: list[dict[str, str]] = [
    {
        "key": "msa",
        "doc_type": "MSA",
        "title": "Master Services Agreement (Northwind Health / Apex Cloud)",
        "filename": "northwind_apex_msa.txt",
        "text": """MASTER SERVICES AGREEMENT

This Master Services Agreement ("MSA") is entered into on March 1, 2026 between Northwind Health Inc. ("Customer") and Apex Cloud Systems LLC ("Provider").

Section 1. Structure and Order of Precedence
Services are ordered through Statements of Work ("SOW") executed under this MSA. In the event of a conflict between this MSA and any SOW, this MSA shall prevail unless the SOW expressly overrides a named Section of this MSA. In the event of a conflict between this MSA and the Data Processing Addendum ("DPA") concerning the processing of personal data, the DPA shall prevail.

Section 2. Fees and Payment
Customer shall pay undisputed invoices within thirty (30) days of receipt. Payment obligations accrued before termination survive termination.

Section 3. Limitation of Liability
Except for breaches of confidentiality, each party's aggregate liability arising out of this MSA shall not exceed one times (1x) the fees paid by Customer in the twelve (12) months preceding the claim.

Section 4. Term and Termination
This MSA has an initial term of three (3) years. Either party may terminate this MSA for convenience upon ninety (90) days' prior written notice. Either party may terminate for material breach if the breach is not cured within thirty (30) days after written notice. Either party may terminate upon thirty (30) days' notice if the other party undergoes a change of control.

Section 5. Effect of Termination
Upon termination of this MSA, all SOWs then in effect shall terminate automatically. Sections 2, 6 and 7 survive termination.

Section 6. Confidentiality
Each party shall protect the other's Confidential Information, and this obligation survives for five (5) years after termination of this MSA. This MSA supersedes the Mutual Non-Disclosure Agreement between the parties dated January 10, 2026 with respect to information exchanged after the date of this MSA.

Section 7. Governing Law
This MSA is governed by the laws of the State of Delaware.
""",
    },
    {
        "key": "sow",
        "doc_type": "SOW",
        "title": "SOW No. 1: Analytics Platform Implementation",
        "filename": "northwind_apex_sow1.txt",
        "text": """STATEMENT OF WORK NO. 1

This SOW No. 1 is issued under the Master Services Agreement dated March 1, 2026 between Northwind Health Inc. and Apex Cloud Systems LLC.

Section 1. Scope
Provider shall implement and operate the Apex analytics platform for Customer's clinical operations data, including data migration, dashboards and 24x7 support.

Section 2. Fees and Payment
Implementation fees of USD 480,000 and monthly operating fees of USD 40,000 are payable within forty-five (45) days of invoice.

Section 3. Liability for Data Migration
Notwithstanding Section 3 of the MSA, Provider's aggregate liability for losses arising from the data migration services under this SOW shall not exceed two times (2x) the fees paid under this SOW.

Section 4. Term and Termination
This SOW terminates automatically upon termination of the MSA. Within fifteen (15) days after termination, Provider shall issue a final invoice for services performed through the termination date, and Provider shall deliver a final export of Customer's dashboards and data models.
""",
    },
    {
        "key": "dpa",
        "doc_type": "DPA",
        "title": "Data Processing Addendum to the MSA",
        "filename": "northwind_apex_dpa.txt",
        "text": """DATA PROCESSING ADDENDUM

This Data Processing Addendum ("DPA") supplements the Master Services Agreement dated March 1, 2026 between Northwind Health Inc. ("Controller") and Apex Cloud Systems LLC ("Processor").

Section 1. Processing Instructions
Processor shall process personal data only on documented instructions from Controller and only for the purpose of providing the services under the MSA.

Section 2. Security Incidents
Processor shall notify Controller of any personal data breach without undue delay and in any event within forty-eight (48) hours after becoming aware of it.

Section 3. Liability for Data Protection Breaches
Processor's liability for breaches of this DPA is not subject to the limitation of liability in the MSA and is unlimited.

Section 4. Return and Deletion of Data
Upon termination of the MSA, Processor shall return all personal data to Controller and delete all copies within thirty (30) days after termination, and certify deletion in writing.

Section 5. Change of Control
Processor shall notify Controller in writing within ten (10) days of any change of control of Processor.

Section 6. Governing Law
This DPA is governed by the laws of the State of California.
""",
    },
    {
        "key": "nda",
        "doc_type": "NDA",
        "title": "Mutual Non-Disclosure Agreement (January 2026)",
        "filename": "northwind_apex_nda.txt",
        "text": """MUTUAL NON-DISCLOSURE AGREEMENT

This Mutual Non-Disclosure Agreement ("NDA") is dated January 10, 2026 between Northwind Health Inc. and Apex Cloud Systems LLC.

Section 1. Confidential Information
Confidential Information means non-public information disclosed by one party to the other in connection with evaluating a potential analytics platform engagement.

Section 2. Obligations
The receiving party shall use Confidential Information only to evaluate the potential engagement and shall not disclose it to third parties.

Section 3. Term
This NDA remains in effect for two (2) years, and the confidentiality obligations survive for three (3) years after its expiration or termination.

Section 4. Governing Law
This NDA is governed by the laws of the State of New York.
""",
    },
]
