# Profile: requirements-spec — requirements specification (SRS / PRD)

Extra checks (step name `profile:<name>`; how to judge them: `reference/steps/c-checks.md`):

- **quality-requirements** — for each quality requirement: is it measurable (number + unit + condition), is a verification method given or obvious, does it depend on something outside the system, is it physically attainable (100 %, "always", "never", zero failures), is it a business goal rather than an acceptance criterion?
- **automation-quality** — every automated / AI function needs a measurable quality requirement (accuracy, error rate, fallback).
- **multiplicity** — multiplicities of the data model (look at the diagram pages) against the wording in the text.
- **traceability** — every requirement / use case ID appears in the traceability matrix.

Example terms: actor, use case, precondition, postcondition, system, stakeholder. Example IDs: `UC-3.2`, `FR-1`, `NFR-2`, `QR-A.1`, `IC-1`, `S-1.4`, `SP-7.3`.

Document-graph node types: use-case, screen, quality-req, data-entity.

## Data (read by the scripts)

```json
{
 "graph": {"node_types": ["use-case", "screen", "quality-req", "data-entity"], "id_types": {"UC": "use-case", "S": "screen", "QR": "quality-req", "NFR": "quality-req"}},
 "title": "requirements specification",
 "detect": {
  "headings": [
   "use cases?\\b",
   "functional requirements?",
   "quality requirements?|non-?functional",
   "data model",
   "consistency (rules|constraints)",
   "kullanım senaryo|işlevsel gereksinim|kalite gereksinim|veri modeli"
  ],
  "ids": [
   "\\bUC-\\d+",
   "\\b(?:FR|NFR)-\\d+",
   "\\bQR-[A-Z]\\.\\d+",
   "\\bS-\\d+\\.\\d+",
   "\\b(?:SP|IC)-\\d+"
  ],
  "keywords": [
   "software requirements",
   "the system shall",
   "actor",
   "use case",
   "precondition",
   "stakeholder",
   "yazılım gereksinim",
   "sistem .*malıdır"
  ]
 },
 "patterns": [
  {
   "name": "UC",
   "regex": "\\bUC-\\d+(?:\\.\\d+|\\.(?:EX|AF|ALT|E|A)(?=\\.\\d))*\\b"
  },
  {
   "name": "IC",
   "regex": "\\bIC-\\d+\\b"
  },
  {
   "name": "QR",
   "regex": "\\bQR-[A-Z]\\.\\d+\\b"
  },
  {
   "name": "FR",
   "regex": "\\bFR-\\d+(?:\\.\\d+)*\\b"
  },
  {
   "name": "NFR",
   "regex": "\\bNFR-\\d+(?:\\.\\d+)*\\b"
  },
  {
   "name": "SP",
   "regex": "\\bSP-\\d+(?:\\.(?:X)?\\d+)*\\b"
  },
  {
   "name": "S",
   "regex": "\\bS-\\d+(?:\\.\\d+)*\\b"
  }
 ],
 "units": [
  {
   "unit": "ECTS",
   "dimension": "credits",
   "regex": "ECTS|AKTS"
  }
 ],
 "concepts": {
  "reply": [
   "reply",
   "replies",
   "respond",
   "yanıt",
   "cevap"
  ],
  "reminder": [
   "remind",
   "hatırlat"
  ],
  "nomination-deadline": [
   "nomination",
   "nominat",
   "aday göster",
   "adaylık"
  ],
  "objection": [
   "objection",
   "object to",
   "appeal",
   "itiraz"
  ],
  "application-deadline": [
   "application",
   "apply",
   "başvuru"
  ],
  "approval": [
   "approv",
   "onay"
  ],
  "payment": [
   "payment",
   "invoice",
   "ödeme",
   "fatura"
  ],
  "fee": [
   "fee",
   "price",
   "ücret",
   "harç"
  ],
  "grant": [
   "grant",
   "scholarship",
   "hibe",
   "burs"
  ],
  "credits": [
   "credit",
   "workload",
   "kredi",
   "ders yükü"
  ],
  "session-timeout": [
   "session",
   "inactivity",
   "oturum",
   "hareketsiz"
  ],
  "password-length": [
   "password",
   "parola",
   "şifre"
  ],
  "response-time": [
   "response time",
   "tepki süresi",
   "yanıt süresi"
  ],
  "file-size": [
   "file size",
   "upload",
   "attachment",
   "dosya",
   "yükle"
  ],
  "retention": [
   "retain",
   "retention",
   "archive",
   "sakla",
   "arşiv"
  ],
  "availability": [
   "availability",
   "uptime",
   "erişilebilirlik",
   "kesinti"
  ]
 },
 "visual": {
  "image_default": "screen",
  "captions": "(?:Screen|Ekran)\\s*[-:]?\\s*(?:[A-Z]{1,3}[-.]?)?\\d|S-\\d+(?:\\.\\d+)*\\b",
  "kinds": [
   {
    "type": "data-model",
    "order": 10,
    "priority": "high",
    "regex": "data[\\s-]model|veri\\s+model|entity[\\s-]relationship|\\bER\\s+diagram|class\\s+diagram|sınıf\\s+diyagram|varlık[\\s-]ilişki"
   },
   {
    "type": "screen",
    "order": 25,
    "priority": "high",
    "regex": "\\bscreen|\\bekran|wire\\s?frame|mock-?up|^\\s*S-\\d"
   }
  ]
 },
 "self_rules": {
  "known_prefixes": [
   "IC",
   "BR",
   "C",
   "INV",
   "CR",
   "CON"
  ]
 },
 "groups": [
  "actors?",
  "users?",
  "roles?",
  "kullanıcı\\w*",
  "aktör\\w*",
  "rol\\w*"
 ],
 "member_headings": [
  "actors?",
  "user (classes|roles)",
  "stakeholders",
  "aktörler",
  "kullanıcı (rolleri|sınıfları)",
  "paydaşlar"
 ],
 "checks": [
  {
   "name": "quality-requirements",
   "title": "Quality requirements measurable and attainable",
   "scanner": "pattern",
   "select": "\\b(?:QR-[A-Z]\\.\\d+|NFR-\\d+)|\\b(?:availab|uptime|response time|perform|reliab|secur|usab|erişilebilir|tepki süresi|güvenli|performans)\\w*",
   "lacking": {
    "number+unit": "@value",
    "condition": "\\b(?:under|when|during|at|for|per|durumunda|altında|sırasında)\\b",
    "verification": "\\b(?:verif|test|measur|monitor|inspect|doğrula|ölç|sına)\\w*"
   },
   "flags": {
    "absolute (attainable?)": "\\b100\\s*%|%\\s*100\\b|\\b(?:always|never|zero|instant\\w*|her zaman|asla|sıfır|anında)\\b",
    "outside the system": "\\b(?:internet|network|third[- ]party|external|user'?s device|ağ bağlantısı|üçüncü taraf|dış sistem)\\b"
   }
  },
  {
   "name": "automation-quality",
   "title": "Automated / AI functions have a measurable quality requirement",
   "scanner": "pattern",
   "select": "\\b(?:automatic(?:ally)?|automated|AI|artificial intelligence|machine learning|classif\\w+|recommend\\w+|OCR|otomatik\\w*|yapay zek\\w+)\\b",
   "lacking": {
    "accuracy or error measure": "\\b(?:accuracy|precision|recall|error rate|false (positive|negative)|doğruluk|hata oranı)\\b"
   }
  },
  {
   "name": "multiplicity",
   "title": "Data model multiplicities match the text",
   "scanner": "pattern",
   "review": true,
   "select": "\\b[01]\\.\\.(?:\\d|\\*|n)|\\b(?:exactly one|only one|at most one|at least one|one or more|zero or more|multiple|several|tek bir|en fazla bir|en az bir|birden (?:fazla|çok))\\b"
  },
  {
   "name": "traceability",
   "title": "Traceability matrix complete",
   "scanner": "matrix",
   "review": true,
   "ids": "\\b(?:UC-\\d+(?:\\.\\d+)*|(?:N?FR)-\\d+(?:\\.\\d+)*|QR-[A-Z]\\.\\d+)\\b",
   "section": "traceability|izlenebilirlik"
  }
 ]
}
```
