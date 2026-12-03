# Profile: cv-resume — CV / résumé

Extra checks (step name `profile:<name>`; how to judge them: `reference/steps/c-checks.md`):

- **dates** — one date format, reverse (or consistently forward) chronology, ranges that end before they start, overlapping positions.
- **contact** — e-mail, phone and a profile link are present and well formed.
- **style** — characters and wording the format rules forbid (read them from the reference / job posting; the defaults below are common ones).
- **page-limit** — page count against the limit.
- **tech-names** — official spelling of technology and product names.

Example terms: experience, education, skills, summary. No ID patterns.

Document-graph node types: position, skill, date-range.

## Data (read by the scripts)

```json
{
 "graph": {"node_types": ["position", "skill", "date-range"]},
 "title": "CV / résumé",
 "detect": {
  "headings": [
   "^(work )?experience$|employment( history)?|iş deneyimi|deneyim",
   "^education$|eğitim( bilgileri)?$",
   "^(technical )?skills$|yetenekler|beceriler",
   "^(summary|profile|objective)$|özet$|profil$",
   "projects$|projeler$",
   "certificat|sertifika",
   "languages$|diller$"
  ],
  "ids": [],
  "keywords": [
   "curriculum vitae",
   "résumé",
   "özgeçmiş",
   "linkedin",
   "github\\.com",
   "references available",
   "gpa",
   "intern(ship)?\\b|staj"
  ]
 },
 "groups": [
  "applicants?",
  "candidates?",
  "positions?",
  "entries",
  "aday\\w*",
  "başvuran\\w*"
 ],
 "member_headings": [
  "experience",
  "employment",
  "iş deneyimi",
  "projects",
  "projeler"
 ],
 "visual": {
  "kinds": []
 },
 "checks": [
  {
   "name": "dates",
   "title": "Date format, chronology, overlaps",
   "scanner": "dates",
   "review": true
  },
  {
   "name": "contact",
   "title": "Contact information",
   "scanner": "require",
   "review": true,
   "require": {
    "e-mail": "[\\w.+-]+@[\\w-]+\\.[\\w.]+",
    "phone": "(?<![\\d.])\\+?(?:\\d[ ()./-]?[ ()]?){9,}\\d(?!\\d)",
    "profile link": "(linkedin\\.com|github\\.com|https?://)\\S*"
   }
  },
  {
   "name": "style",
   "title": "Forbidden characters and style",
   "scanner": "pattern",
   "review": true,
   "select": "[★●■►✓✔❖➤]|!{1,}|\\b(?:I am|my|me|responsible for|ben|benim)\\b|—"
  },
  {
   "name": "page-limit",
   "title": "Page limit",
   "scanner": "length",
   "review": true
  },
  {
   "name": "tech-names",
   "title": "Official spelling of technology names",
   "scanner": "variants",
   "review": true,
   "official": {
    "JavaScript": [
     "javascript",
     "Javascript",
     "Java Script"
    ],
    "TypeScript": [
     "typescript",
     "Typescript"
    ],
    "GitHub": [
     "Github",
     "github"
    ],
    "PostgreSQL": [
     "Postgresql",
     "postgreSQL",
     "PostGreSQL"
    ],
    "MySQL": [
     "Mysql",
     "mySQL"
    ],
    "Node.js": [
     "NodeJS",
     "Nodejs",
     "node js"
    ],
    "iOS": [
     "IOS",
     "Ios"
    ],
    "macOS": [
     "MacOS",
     "Macos"
    ],
    "Docker": [
     "docker"
    ],
    "Kubernetes": [
     "kubernetes"
    ],
    "Python": [
     "python"
    ],
    "LinkedIn": [
     "Linkedin"
    ]
   }
  }
 ]
}
```
