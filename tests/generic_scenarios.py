"""The small synthetic documents (target + reference, one planted defect per check) of score_generic.py and score_graph.py."""
CV = dict(
    profile="cv-resume",
    ref="""
Job posting: backend developer
Every position listed in the CV must state its start and end date.
The application must include the following documents:
- Curriculum vitae
- Cover letter
- Reference list
- Diploma copy
Candidates need at least 3 years of experience.
""", target="""
Curriculum Vitae
Ayşe Demir
E-mail: ayse.demir@example.com
Summary
Developer with 7 years of experience in javascript.
As required by the job posting, I hold a security clearance.
Experience
Backend Developer at Acme, 03/2021 - Present
Intern at Beta, June 2019 - May 2018
I kept the build pipeline, which must be fast.
Education
BSc Computer Engineering, 2014 - 2018
Skills
Built the KPI dashboard with email notifications.
Projects
Documents attached: Curriculum vitae, Cover letter, Diploma copy.
Portfolio review workflow, step 1: the student submits a portfolio.
Step 2: the reviewer approves the portfolio.
The workflow also issues a signed certificate at the end.
Sample record: Mehmet Kaya, invoice date 12.03.2024.
Sample screen: Mehmet Kaya, invoice date 15.03.2024.
""",
    group=("Every position listed in the CV must state its start and end date.", ["Backend Developer", "Intern"]),
    lists=("must include the following documents", ["Curriculum vitae", "Cover letter", "Diploma copy"], "Documents attached", "Reference list"),
    planted={"values": "7 year", "reverse": "security clearance", "terms": "KPI", "vague": "must be fast", "outcomes": "signed certificate", "examples": "Mehmet Kaya",
             "profile:dates": "ends before it starts", "profile:tech-names": "javascript"})

CONTRACT = dict(
    profile="contract-policy",
    ref="""
Company supplier policy
All parties must sign the confidentiality annex.
Every contract shall include the following clauses:
- Confidentiality
- Data protection
- Termination
- Liability
Payments are made within 30 days.
""", target="""
Service Agreement
This agreement is made between the parties named below.
1. Parties
- Provider
- Client
2. Definitions
"Services" means the hosting work described in Article 3.
3. Obligations of the Provider
The Provider shall deliver the services in an appropriate manner.
4. Payment
The Client shall pay within 45 days.
5. Contents
This agreement has these clauses: Confidentiality, Termination, Liability.
6. Notices
In accordance with the supplier policy, invoices are kept for 12 years.
Disputes are settled as described in Article 14.
The SLA report is sent by e-mail and by email.
7. Termination
Exit procedure, step 1: a party submits a notice.
Step 2: the other party approves the exit plan.
The procedure closes when the provider transfers the data and updates the asset register.
8. Confidentiality
Example invoice: Jane Porter, 01.02.2026, 500 EUR.
Example receipt: Jane Porter, 01.02.2026, 550 EUR.
""",
    group=("All parties must sign the confidentiality annex.", ["Provider", "Client"]),
    lists=("include the following clauses", ["Confidentiality", "Termination", "Liability"], "has these clauses", "Data protection"),
    planted={"values": "45 day", "reverse": "invoices are kept", "terms": "SLA", "vague": "appropriate manner", "outcomes": "asset register", "examples": "Jane Porter",
             "profile:defined-terms": "«Services»", "profile:clause-references": "Clause 14"})

SPEC = dict(
    profile="requirements-spec",
    ref="""
Mobility office rules
All staff who access student records must sign in with two factors.
The agreement requires wet signatures from the following:
- Student
- Departmental coordinator
- Host institution
Accounts are locked after 5 failed attempts.
Appeals are answered within 10 days.
""", target="""
Software Requirements Specification
1. Actors
- Student
- Coordinator
- Administrator
2. Use cases
UC-1 Sign in
UC-2 Submit application
3. Functional requirements
FR-1 The system shall store the application.
FR-2 The system shall let all staff sign in with two factors.
FR-3 The system shall lock an account for 30 minutes after 5 failed attempts.
FR-4 Wet signatures are collected from: Student, Departmental coordinator.
4. Quality requirements
QR-G.4 The system shall be available 100% of the time even without internet.
QR-G.5 The system shall respond fast.
5. Screens
The GPA field is exported by e-mail and by email.
6. Process
Step 1: the student submits the application.
Step 2: the coordinator approves it.
Step 3: the system records the decision and updates the registry.
Screen sample: Elif Yilmaz, 02.03.2026.
Table sample: Elif Yilmaz, 05.03.2026.
Appendix B Interim rules
Late applications are accepted for 3 days.
""",
    group=("All staff who access student records must sign in with two factors.", ["Coordinator", "Administrator"]),
    lists=("wet signatures from the following", ["Student", "Departmental coordinator"], "Wet signatures are collected", "Host institution"),
    planted={"values": "30 minute", "reverse": "Late applications", "terms": "GPA", "vague": "respond fast", "outcomes": "updates the registry", "examples": "Elif Yilmaz",
             "profile:quality-requirements": "100% of the time"})

ABSTRACT = ("Label noise lowers accuracy in many small datasets and we measure how strongly it does so with three common loss functions, "
            "two sampling methods and a simple filter that removes suspicious examples before training starts.")

PAPER = dict(
    profile="academic-paper",
    ref="""
Journal author guidelines
All authors must state their affiliation.
Every submission must include the following sections:
- Abstract
- Method
- Limitations
- References
The abstract must not exceed 25 words.
""", target=f"""
A Study of Label Noise
Authors
- Deniz Aksoy
- Mert Can
Abstract
{ABSTRACT}
1 Introduction
This paper studies label noise in small datasets.
As required by the author guidelines, the data are available on request.
2 Related work
Earlier studies examined noisy labels [1] and later ones extended them [4].
Figure 3 shows the accuracy of each model.
3 Method
We trained each model for 40 hours.
The evaluation script must respond fast.
Quality is measured with BLEU on e-mail and email corpora.
Figure 1: Overview of the setup
Figure 2: Noise levels
The setup is shown in Figure 1 and the levels in Figure 2.
4 Results
Our annotation workflow, step 1: a worker submits labels.
Step 2: a reviewer approves the labels.
The workflow finally publishes a cleaned dataset.
Sample entry: Ali Veli, 01.02.2026.
Sample table: Ali Veli, 09.02.2026.
5 Conclusion
Label noise matters.
References
[1] A. Writer, Noisy labels, 2021.
[3] B. Writer, Robust losses, 2022.
""",
    group=("All authors must state their affiliation.", ["Deniz Aksoy", "Mert Can"]),
    lists=("include the following sections", ["Abstract", "Method", "References"], "Abstract", "Limitations"),
    planted={"values": "40 hour", "reverse": "author guidelines", "terms": "BLEU", "vague": "respond fast", "outcomes": "cleaned dataset", "examples": "Ali Veli",
             "profile:float-references": "Figure 3 is cited", "profile:bibliography": "Reference 4 is cited", "profile:abbreviations": "BLEU",
             "profile:venue-format": f"{len(ABSTRACT.split())} words: compare"},
    also=[("profile:bibliography", "Reference 3 is never cited")])

REPORT = dict(
    profile="report-assignment",
    ref="""
Course assignment brief
All group members must sign the declaration.
The report must contain the following sections:
- Introduction
- Method
- Discussion
- References
Submit the report as a PDF of at most 80 words.
""", target="""
Software Engineering course, report submitted by group 4
Student number: 2026001
Group members
- Ece Polat
- Cem Aydin
1 Introduction
As required by the assignment brief, we left out the manager interviews.
We spent 55 hours on the project.
The prototype must be user-friendly.
The REST client was tested with e-mail and email addresses.
2 Findings
Our review process, step 1: a student submits a draft.
Step 2: the tutor approves the draft.
The process ends when the system issues a grade certificate.
Example record: Veli Demir, 03.03.2026.
Example screen: Veli Demir, 07.03.2026.
Pairing helps according to earlier work [1] and [3].
3 Discussion
Pairing reduced defects.
References
[1] C. Writer, Pair programming, 2019.
[2] D. Writer, Code reviews, 2020.
""",
    group=("All group members must sign the declaration.", ["Ece Polat", "Cem Aydin"]),
    lists=("contain the following sections", ["Introduction", "Discussion", "References"], "1 Introduction", "Method"),
    planted={"values": "55 hour", "reverse": "assignment brief", "terms": "REST", "vague": "user-friendly", "outcomes": "grade certificate", "examples": "Veli Demir",
             "profile:required-sections": "sections found", "profile:submission-format": "page count unknown", "profile:citations": "Source 3 is cited"},
    also=[("profile:citations", "Source 2 is never cited")])
