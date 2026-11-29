# Profile: report-assignment — report / assignment

Extra checks (step name `profile:<name>`; how to judge them: `reference/steps/c-checks.md`):

- **required-sections** — every section the assignment brief requires is present and has content.
- **submission-format** — file type, length, cover page, naming rules of the brief.
- **citations** — sources are cited in the text and listed; the required citation style is used.

Example terms: assignment, submission, introduction, discussion, appendix.

## Data (read by the scripts)

```json
{
 "title": "report / assignment",
 "detect": {
  "headings": [
   "^(\\d+\\.?\\s*)?introduction$|^giriş$",
   "discussion|tartışma",
   "(references|sources)$|kaynak(ça|lar)",
   "appendix|ekler",
   "conclusion|sonuç"
  ],
  "ids": [],
  "keywords": [
   "assignment",
   "submitted (to|by)",
   "student (number|id)",
   "course",
   "lecturer|instructor",
   "ödev",
   "öğrenci (no|numarası)",
   "ders(in)? adı",
   "teslim"
  ]
 },
 "groups": [
  "students?",
  "group members?",
  "öğrenci\\w*",
  "grup üyeleri"
 ],
 "member_headings": [
  "group members",
  "authors",
  "grup üyeleri",
  "hazırlayanlar"
 ],
 "visual": {
  "kinds": []
 },
 "checks": [
  {
   "name": "required-sections",
   "title": "Sections required by the brief",
   "scanner": "headings",
   "review": true
  },
  {
   "name": "submission-format",
   "title": "Submission format",
   "scanner": "length",
   "review": true
  },
  {
   "name": "citations",
   "title": "Sources cited and listed",
   "scanner": "refs",
   "review": true,
   "pairs": [
    {
     "kind": "Source",
     "define": "^\\s*\\[(\\d+)\\]\\s+\\S",
     "cite": "\\[(\\d+(?:\\s*[,–-]\\s*\\d+)*)\\]"
    }
   ]
  }
 ]
}
```
