# Profile: academic-paper — academic paper

Extra checks (step name `profile:<name>`; how to judge them: `reference/steps/c-checks.md`):

- **float-references** — every figure, table and equation is numbered and cited in the text, and every citation has a target.
- **bibliography** — in-text citations and the reference list match both ways.
- **abbreviations** — each abbreviation is expanded at first use.
- **venue-format** — page limit, section order and abstract length of the journal / conference (read them from the reference).

Example terms: abstract, related work, method, evaluation, threats to validity.

Document-graph node types: citation, reference, equation.

## Data (read by the scripts)

```json
{
 "graph": {"node_types": ["citation", "reference", "equation"], "id_types": {"Equation": "equation"}},
 "title": "academic paper",
 "detect": {
  "headings": [
   "^abstract$|^özet$",
   "related work|literature review|ilgili çalışmalar",
   "method(s|ology)?$|yöntem",
   "(results|evaluation|experiments)$|bulgular",
   "^references$|bibliography|kaynakça",
   "conclusions?$|sonuç(lar)?$"
  ],
  "ids": [
   "\\[\\d+\\]",
   "\\b(?:Fig\\.|Figure|Şekil)\\s*\\d"
  ],
  "keywords": [
   "we propose",
   "this paper",
   "et al\\.",
   "doi",
   "keywords",
   "bu çalışmada",
   "arXiv"
  ]
 },
 "groups": [
  "authors?",
  "reviewers?",
  "figures?",
  "tables?",
  "yazar\\w*"
 ],
 "member_headings": [
  "authors?",
  "yazarlar"
 ],
 "visual": {
  "kinds": [
   {
    "type": "equation",
    "order": 45,
    "priority": "medium",
    "regex": "\\b(?:Equation|Eq\\.|Denklem)\\b"
   }
  ],
  "captions": "(?:Equation|Eq\\.|Denklem)\\s*\\(?\\d"
 },
 "checks": [
  {
   "name": "float-references",
   "title": "Figure / table / equation references",
   "scanner": "refs",
   "review": true,
   "pairs": [
    {
     "kind": "Figure",
     "define": "^\\s*(?:Figure|Fig\\.|Şekil)\\s*(\\d+)\\s*[:.–—-]",
     "cite": "\\b(?:Figure|Fig\\.|Şekil)\\s*(\\d+)"
    },
    {
     "kind": "Table",
     "define": "^\\s*(?:Table|Tablo)\\s*(\\d+)\\s*[:.–—-]",
     "cite": "\\b(?:Table|Tablo)\\s*(\\d+)"
    },
    {
     "kind": "Equation",
     "define": "\\((\\d+)\\)\\s*$",
     "cite": "\\b(?:Equation|Eq\\.|Denklem)\\s*\\(?(\\d+)"
    }
   ]
  },
  {
   "name": "bibliography",
   "title": "Citations and reference list match",
   "scanner": "refs",
   "review": true,
   "pairs": [
    {
     "kind": "Reference",
     "define": "^\\s*\\[(\\d+)\\]\\s+\\S",
     "cite": "\\[(\\d+(?:\\s*[,–-]\\s*\\d+)*)\\]"
    }
   ]
  },
  {
   "name": "abbreviations",
   "title": "Abbreviations expanded at first use",
   "scanner": "acronyms",
   "review": true
  },
  {
   "name": "venue-format",
   "title": "Venue rules: pages, section order, abstract length",
   "scanner": "length",
   "review": true,
   "section": "^(abstract|özet)$"
  }
 ]
}
```
