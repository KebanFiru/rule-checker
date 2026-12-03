# Profile: contract-policy — contract / policy

Extra checks (step name `profile:<name>`; how to judge them: `reference/steps/c-checks.md`):

- **defined-terms** — a defined term is used with the same spelling and capitalisation, and only after / according to its definition.
- **obligations** — every party's obligations are complete (a duty of one side has its counterpart, deadline and consequence).
- **terms-and-amounts** — periods, dates and amounts agree across clauses.
- **clause-references** — "see Article n" points to the clause that really holds that content.

Example terms: Party, Effective Date, Confidential Information, shall, termination.

Document-graph node types: party, obligation, clause.

## Data (read by the scripts)

```json
{
 "graph": {"node_types": ["party", "obligation", "clause"], "actor_types": ["party"]},
 "title": "contract / policy",
 "detect": {
  "headings": [
   "^(\\d+\\.?\\s*)?definitions$|tanımlar",
   "(obligations|duties) of|yükümlülükler",
   "term(ination)?$|fesih|süre ve fesih",
   "general provisions|genel hükümler",
   "confidentiality|gizlilik",
   "(purpose|scope)( and scope)?$|amaç|kapsam",
   "governing law|uygulanacak hukuk|yetkili mahkeme"
  ],
  "ids": [
   "\\b(?:Article|Clause|Madde)\\s+\\d+"
  ],
  "keywords": [
   "agreement",
   "the parties",
   "hereinafter",
   "shall not",
   "liabilit",
   "this policy",
   "sözleşme",
   "taraflar",
   "işbu",
   "yürürlük",
   "politika"
  ]
 },
 "groups": [
  "part(?:y|ies)",
  "employees?",
  "signator(?:y|ies)",
  "contractors?",
  "suppliers?",
  "taraf\\w*",
  "çalışan\\w*",
  "imzacı\\w*"
 ],
 "member_headings": [
  "parties",
  "taraflar",
  "definitions",
  "tanımlar"
 ],
 "visual": {
  "kinds": [
   {
    "type": "signature",
    "order": 15,
    "priority": "high",
    "regex": "\\bsignature|\\bsigned|\\bstamp|\\bimza|\\bkaşe|\\bmühür"
   }
  ],
  "captions": "(?:Signature|İmza)\\b"
 },
 "checks": [
  {
   "name": "defined-terms",
   "title": "Defined terms used consistently",
   "scanner": "defined-terms",
   "review": true
  },
  {
   "name": "obligations",
   "title": "Obligations of each party complete",
   "scanner": "pattern",
   "review": true,
   "select": "\\b(?:shall|must|agrees to|undertakes|yükümlüdür|zorundadır|taahhüt eder|[a-zçğıöşü]+(?:malı|meli)dır)\\b",
   "lacking": {
    "time limit": "@value"
   }
  },
  {
   "name": "terms-and-amounts",
   "title": "Periods, dates and amounts consistent",
   "scanner": "dates",
   "review": true
  },
  {
   "name": "clause-references",
   "title": "Clause references correct",
   "scanner": "refs",
   "review": true,
   "pairs": [
    {
     "kind": "Clause",
     "define": "^\\s*(?:(?:Article|Clause|Madde)\\s+)?(\\d+(?:\\.\\d+)*)(?:[.)]|\\s*[-–—:])?\\s+[A-ZÇĞİÖŞÜ]",
     "cite": "\\b(?:Article|Clause|Section|Madde)\\s+(\\d+(?:\\.\\d+)*)",
     "uncited": false
    }
   ]
  }
 ]
}
```
