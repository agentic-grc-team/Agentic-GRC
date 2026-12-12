# HU-12: document passages relevant to controls

| Field | Value |
| --- | --- |
| Story | HU-12 (AGRC-122): identify document passages relevant to controls |
| Implementation | `backend/app/services/passage_matching.py`, `GET .../assessments/{assessment_id}/passage-matches` |
| Owner | Mihailo |
| Used by | HU-13 answer proposals (AGRC-129, Natalia), the consultant's passage view (Miloš), HU-12 tests (AGRC-128, Abedin) |
| Status | Matcher `lexical-0.5` (terms for the 22 csf-0.3 controls); acceptance criteria below are proposed by the PO |

## What it does

For one assessment, the text extracted from each uploaded evidence file is split into passages, and each passage is checked against each in-scope control. A match says which file and which control, where the passage is, a literal excerpt, which terms matched and how confident the matcher is.

The files checked are the organization's files of this assessment and its files that belong to no assessment, the same files that can be linked to the assessment's controls. Other assessments and other organizations are never read.

Matches are computed on demand and not stored: there is nothing to keep in sync when a file is uploaded or a matcher changes, and the same text always gives the same matches. `matcher_version` tells one matcher apart from the next. Nothing is written to the decision trace, because reading matches is not a decision; HU-13 records `evidence_extracted` when it creates a proposal from a match.

## A match is not evidence

A match only says that a passage is about a control. It never says the control is implemented: a policy proves intent, not implementation (Aligo's evidence rubric), and only a consultant verifies evidence. So matches:

- never link a file to a control by themselves. `linked` shows whether someone already did, so the consultant can link the file with the existing `POST /evidence/{id}/controls`;
- never change a control result, and never count as `evidence_refs`;
- are the input of HU-13, where the representative confirms an answer before it is used.

## How passages are matched (`lexical-0.5`)

- **Passages.** A passage ends at a blank line, a heading, a page break or about 700 characters. Wrapped PDF lines of one paragraph stay together. A heading (numbered like `3.2 Access Review`, in capitals, or a short line ending with a colon) becomes the `section` of the passages under it. A short line in Title Case is not taken as a heading, because it may be a sentence without a final period and would then never appear in an excerpt.
- **Terms.** Each control has core terms and supporting terms, in English and Spanish (clients upload Spanish policies). Text and terms are compared in lower case without accents, as whole words, allowing hyphens and a plural on every word: `Autenticación multifactor` matches `autenticacion multifactor`, `multi-factor` matches `multi factor`, and `deshabilitar la cuenta` matches `deshabilitar las cuentas` (Spanish pluralises the whole phrase, not only its last word).
- **Match.** A passage matches a control only when it is about the control itself: it has a core term of its own, or a supporting term under a heading that has a core term. A heading never makes a match on its own (a date under an `MFA` heading is not MFA evidence), and supporting terms alone (`employee`, `quarterly`, `administrator`) never make a match either.
- **Confidence.** One core term gives 0.55; each further core term or supporting term (up to three) adds 0.1, capped at 0.95. It is a ranking signal, not a calibrated probability. For HU-13 we suggest a threshold of **0.65**, a core term plus one more signal, rather than 0.6.
- **Limits per file.** At most three passages per file and control, most confident first.
- **Context words.** Some controls also have context words (`ControlTerms.context`): a passage matches them only if one of those words is in the passage or its heading. The practice behind "inventario de equipos", "escalar a la gerencia", "triage" or "la política fue aprobada" is an IT or security practice only in an IT or security text; in an HR, finance, customer-service, facilities or occupational-safety policy it is not. A heading such as "POLÍTICA DE SEGURIDAD DE LA INFORMACIÓN" gives the context to every passage under it, so "Esta política fue aprobada por la Junta Directiva" still matches GV.PO-01 inside the security policy. Context words never make a match on their own and do not change the confidence.
- **Controls without terms.** An in-scope control without terms gets no match and is listed in `controls_without_terms`, so "no terms yet" is never read as "no relevant passage". Since `lexical-0.3` every control of demo-0.2 and csf-0.3 has terms; a test checks that every control in a knowledge-base scope has them or is listed in `CONTROLS_AWAITING_TERMS` (`app/services/assessment_scope.py`), which is empty now and is where a future knowledge base lists the controls it adds before their terms are written.

## The match contract (answers D1 in the HU-13 design)

| Field | Notes |
| --- | --- |
| `organization_id`, `assessment_id` | Always the requested organization and assessment |
| `assessment_control_id`, `control_code` | The in-scope control |
| `evidence_file_id`, `file_name` | The uploaded file |
| `reference` | `document_span:<file id>`, with `#page=<n>` when the page is known (trace-schema format) |
| `locator` | `page` (null when unknown), `section` (nullable), `char_start`, `char_end` (end exclusive) in the file's `extracted_text` |
| `excerpt` | Literal passage text, whitespace collapsed, at most 300 characters around the first core term |
| `matched_terms` | Core terms first, then supporting terms: the explanation of the match |
| `confidence` | 0–1, see above |
| `matcher_version` | `lexical-0.5` |
| `verification` | Always `not_verified`: a match is a suggestion, never verified evidence. Same marker as linked files in the report ("Not yet verified by Aligo") |
| `linked` | The file is already linked to this control. Linking does not verify it either |

This is the contract in section 2 of `hu13-evidence-answer-proposals.md`, plus `control_code`, `file_name`, `reference`, `matched_terms`, `verification` and `linked`.

## Pages

Since HU-12, PDF pages are joined with a form feed (`\f`) in `extracted_text`, so a passage knows its page. Files uploaded before, single-page PDFs and DOCX/TXT/CSV/XLSX files have no page breaks: their `page` is null and the `section` and character range locate the passage.

## Proposed acceptance criteria (PO)

| AC | Given / When / Then |
| --- | --- |
| 1 | **Given** an uploaded document with a passage about an in-scope control, **when** a member asks for the assessment's passage matches, **then** the passage is listed for that control with the file, its location (page when known, section, character range) and a literal excerpt of at most 300 characters. |
| 2 | **Given** a match, **when** it is shown, **then** it states the terms that matched, a confidence and the matcher version, so the consultant can see why it was proposed. |
| 3 | **Given** English and Spanish documents, **when** they are matched, **then** both languages are recognised, accents included. |
| 4 | **Given** a document with no passage about a control, **when** the matches are listed, **then** no match is invented for that control. |
| 5 | **Given** a match, **when** it is listed, **then** it is not treated as verified evidence: no file is linked and no result changes until a person acts. |
| 6 | **Given** a user without an active membership in the organization, or documents of another organization or assessment, **when** matches are requested, **then** the user gets 404 and no other organization's or assessment's document is read. |

The tests for these criteria are `backend/tests/test_passage_matching.py` (matcher) and `backend/tests/test_passage_matching_api.py` (API, PostgreSQL). The acceptance tests through the whole flow are AGRC-128.

## Spanish policies (`lexical-0.2`, AGRC-234)

`lexical-0.1` found 9 of the 18 relevant passages, and matched 2 of the 17 that must match nothing ("recertificación de competencias"), in a labelled set of Spanish policy text ([`backend/evals/passage_cases_es.yaml`](../../backend/evals/passage_cases_es.yaml)): only the last word of a term could be plural, and common phrasings were missing ("desactiva el usuario", "se revocan todos los accesos", "autenticación de dos factores", "revisión de privilegios"). `lexical-0.2` allows a plural on every word and adds those terms; it finds 17 of 18, and none of the 17 passages that must match nothing.

Some Spanish words are traps, so they are supporting terms or are only used in a longer phrase:

| Text | Why it is not a core term |
| --- | --- |
| "permisos" | Also means leave ("permisos de vacaciones"); the review terms say whose permissions ("revisan los permisos de los usuarios") |
| "terminación del contrato", "finalizar la relación laboral" | Also used for suppliers and payroll, like "termination of employment" |
| "código de verificación", "token" | Also used for orders and banking |
| "retiro", "baja" alone; "retiro de personal", "retiro del colaborador" | "Retiro de cesantías" is a payroll withdrawal, and "retiro de personal" is also used for severance ("liquidar las prestaciones"); computers are also "dados de baja". The "retiro" phrases are supporting terms only |
| "recertificación", "recertifican" alone | Also used for skills and training ("recertificación de competencias"); the terms say it is about access ("recertificación de accesos"). The English term is now "recertification of access" for the same reason |

Known miss: a passage that describes MFA without naming it ("además de la contraseña, el usuario digita un código que llega a su celular"). The test marks it as an expected failure, so a matcher that finds it is noticed.


## The csf-0.3 controls (`lexical-0.3`)

`lexical-0.3` adds English and Spanish terms for the 19 subcategories csf-0.3 adds to the demo scope (ID.AM-01, ID.AM-02, ID.AM-05, ID.AM-07, PR.AA-02, PR.DS-01, PR.DS-02, PR.DS-11, DE.CM-01, DE.CM-03, DE.CM-09, GV.PO-01, GV.PO-02, RS.MA-02, RS.MA-03, RS.MA-04, RS.MA-05, RC.RP-02, RC.RP-05). The core terms name the practice each question asks about (an inventory, encryption at rest, a backup, an escalation matrix); words that only set the scene (laptop, incident, policy, quarterly) are supporting terms.

Some passages match more than one control on purpose, where the knowledge base maps one question to several subcategories: a generic asset inventory or CMDB matches ID.AM-01 and ID.AM-02 (question AST-03), and round-the-clock monitoring by a security operations center matches DE.CM-01, DE.CM-03 and DE.CM-09 (question LOG-02).

Words that are traps in policy text are supporting terms or are only used in a longer phrase:

| Text | Why it is not a core term |
| --- | --- |
| "escalation", "escalada", "escalamiento" | Also the attack ("privilege escalation", "escalada de privilegios"); the terms say what is escalated or to whom ("escalation matrix", "se escala a", "matriz de escalamiento") |
| "https", "vpn" | A URL in a policy has "https", and access policies name the VPN as an access route; the core terms say the connection is encrypted ("only HTTPS", "TLS", "correo cifrado") |
| "respaldo" | Also means backing ("con el respaldo de la gerencia"); the terms say what is backed up ("respaldo de la información") |
| "clave" | Also a password; the key terms say they are encryption keys ("claves de cifrado") |
| "personal account" | Also a private email account; PR.AA-02 uses "individual account", "shared account", "personal e intransferible" |
| "phishing", "software malicioso" | Also awareness drills and the malware check of a restored system (RC.RP-05); DE.CM-09 uses "anti-phishing", "email filtering", "antivirus", "EDR" |
| "monitoring service", "servicio de monitoreo" | Also uptime and availability monitoring; DE.CM-01, DE.CM-03 and DE.CM-09 use "security monitoring service", "servicio de monitoreo de seguridad" |
| "sign-in", "inicio de sesión", "Microsoft 365" | Every MFA policy names them; DE.CM-03 uses "audit log", "sign-in log", "unusual sign-in" |
| "severity level", "nivel de severidad" | Vulnerabilities and audit findings have them too; RS.MA-03 uses "incident severity", "severidad del incidente" |
| "reviewed and updated" | Inventories and plans are reviewed and updated too; GV.PO-02 says it is the policy ("la política será revisada") |

The review of #121 found the same practice outside IT and security: 15 passages from ordinary Colombian HR, finance, customer-service, facilities and health-and-safety policies ("la política de vacaciones fue aprobada por la gerencia", "el inventario de activos fijos", "escalar a la gerencia comercial", "el triaje de pacientes", "el plan de recuperación de cartera") matched, 9 of them above the 0.65 proposal threshold. Context words fix this for ID.AM-01, ID.AM-02, PR.DS-11, DE.CM-03, GV.PO-01, GV.PO-02, RS.MA-02 to RS.MA-05, RC.RP-02 and RC.RP-05 without losing their IT and security passages. The context lists avoid words with a second meaning: "seguridad" alone and "política de seguridad" are also occupational safety ("seguridad y salud en el trabajo"), so the security context is "seguridad de la información", "ciberseguridad", "incidente de seguridad" and similar. A second check found three more: "security" alone is also a security guard, so the English security context uses "information security", "security incident", "security team" and similar; "backup" alone is also a person ("each manager names a backup who approves the requests in the HR system"), so PR.DS-11 uses phrases that say what is copied ("backups", "backup of", "backed up", "daily backup"). The same check found two misses, now matched: "configuration management database" written out (ID.AM-01 and ID.AM-02), and the round-the-clock services that matched DE.CM-01 and DE.CM-09 but not DE.CM-03 ("MDR", "managed detection", "centro de operaciones de seguridad", "monitoreo 24/7").

Three checks keep the terms honest: every new control has an English passage that matches exactly it, and 27 English traps match nothing (`tests/test_passage_matching.py`); the Spanish set in `evals/passage_cases_es.yaml` now has 37 passages about the new controls and 25 more traps, 16 of them from the review above, and each passage must match exactly its expected controls among all 22 controls of csf-0.3; and every question that maps to a new control has an evidence example in the knowledge base that matches one of its controls when it sits under the question's module as a heading, so the terms recognise the evidence the questions ask for.
## Spanish contractions and SOC (`lexical-0.4`)

A third check of #121 found two real security passages without a match. "Todo incidente de seguridad de la información se escala al CISO" missed RS.MA-04, because Spanish contracts "a el" to "al" and the term was `se escala a`. "El SOC monitorea los registros de los firewalls 24/7" missed DE.CM-01, because neither the acronym nor the plural "de los firewalls" was a term. `lexical-0.4` adds the contracted and plural-verb phrasings for RS.MA-04 (`escalar al`, `se escala al`, `escalado al`, `se escalan a`, `se escalan al`) and `registro de los firewall` / `log de los firewall` for DE.CM-01. Each word of a term may already be plural, so these also cover "registros de los firewalls" and "logs de los firewalls". "SOC" is only a supporting term: "SOC 2" is also an audit report, which says nothing about monitoring, so the acronym alone never makes a match. The RS.MA-04 context words still apply, so "la tarifa se escala al índice de precios" or a customer complaint escalated to a supervisor match nothing.

## Word tables (`lexical-0.5`, AGRC-273)

Policies keep control matrices and RACI tables in Word tables. Extraction reads the document body in order (AGRC-208), and since AGRC-273:

- Every table row is a passage of its own: `cell | cell | cell`, with a blank line before and after. A match points at the row, its `char_start`/`char_end` cover exactly that row, and the excerpt is the row.
- A cell with several paragraphs stays on its row's line (paragraphs joined with ` / `).
- A row is never taken as a heading, even when it starts with a number (`1 | IT Security | …`) or is in capitals (`MFA | SÍ`). Before, such a row became a section and its text was never matched.
- A paragraph in a Word heading style (Heading, Title, Título, Encabezado) ends with `:` in the extracted text when it would not be read as a heading otherwise, so the rows of a table under "Autenticación multifactor" keep that section. A heading's core term with a supporting term in the row is a match (for example "Administradores | Obligatorio con llave de seguridad", 0.75), which is enough for an HU-13 proposal.

The splitting rule changed, so the matcher is now `lexical-0.5`. Files uploaded before keep the text extracted at upload; only new uploads get the row-by-row text. Tests: `tests/test_docx_tables.py` (Spanish and English tables).

## Aligo's Spanish test documents (Q8)

On 11 December 2026 Aligo sent three Spanish documents of one fictional organization, written in the style of the policies its clients send, with 13 expected judgments, one per document and subcategory (Q8). At Aligo's request the documents and their labels stay out of this repository, so this section gives only the result and quotes none of their text. They were matched with `lexical-0.5` against the 22 csf-0.3 subcategories, on the text an upload extracts:

| Document | Expected subcategories | Subcategories with a proposed passage |
| :-- | :-- | :-- |
| Access-control policy, approved | GV.PO-01, GV.PO-02, PR.AA-01, PR.AA-03, PR.AA-05 | PR.AA-03, PR.AA-05; also PR.AA-02, which Aligo does not expect |
| Backup and restore procedure with its test records, approved | RC.RP-02, RC.RP-05, PR.DS-11, ID.AM-05 | RC.RP-02, RC.RP-05, PR.DS-11 |
| Incident procedure, unapproved draft | RS.MA-02, RS.MA-03, RS.MA-04, GV.PO-01 | none |

Five of the 13 expected subcategories get a proposed passage, and for each of them the proposals include a passage Aligo quotes. One proposal is not expected: a passage on unique, named accounts matches PR.AA-02 through its supporting term for shared accounts, while Aligo places it under PR.AA-01. A match is not a judgment (see "A match is not evidence"): whether a document is sufficient, partial or insufficient, which is what Aligo's labels give, is decided in HU-13 and by the consultant. This measures only which passages reach them.

The eight misses have four causes. Each was checked with sentences of our own, not Aligo's:

- **A verb form the terms do not list.** The terms have the infinitive and the form with "se" ("deshabilitar la cuenta", "se deshabilita la cuenta"), not the third person without "se", so a sentence saying which team disables the accounts of people who leave matches no PR.AA-01 term.
- **A word inside a term.** Terms are whole phrases, so an adverb between "se escalan" and "a" leaves RS.MA-04 without a match.
- **Security context only from the passage and its section.** RS.MA-02 and GV.PO-02 need a security word in the passage or in its section heading, not in the document title. In a document whose title says what it is about, a paragraph on telling a false positive from an incident, or on reviewing "this policy" once a year, therefore gets no match.
- **No terms for what the passage shows.** A severity table (RS.MA-03), the approval line of a document control table (GV.PO-01) and recovery tiers by business impact (ID.AM-05, which they match as RC.RP-02) use none of the terms of those subcategories.

## Not in this version

- Tables nested inside a table cell, and text in headers, footers and text boxes, are not extracted.
- Lexical matching misses paraphrases that use none of the terms. An embedding or model-based matcher can replace it behind the same contract with a new `matcher_version`, measured on an eval set (the Halverston corpus in Aligo's handover is a good base).
- No screen yet; the consultant view is Miloš's task.
