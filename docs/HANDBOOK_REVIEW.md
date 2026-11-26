# Handbook review and source limitations

## Evidence available

The four-member project task sheet was available in full. A retained conversation
summary describes a shared Algorithm Handbook of at most two pages and separates
it from the personal report and the two quiz questions. The original Group Seminar
and Final Project course files were not recovered from the referenced chat,
local task files or the connected Drive search. Consequently this review does not
certify compliance with the complete instructor rubric or assign a predicted grade.

## Requirement checks

| Item | Evidence level | Current result |
| --- | --- | --- |
| Shared algorithm teaching handout | Retained course summary | Covered; explains the common algorithm rather than an individual experiment report |
| At most two pages | Retained course summary | Companion PDF rendered and verified as two pages |
| English repository content | Explicit user instruction | English Markdown and PDF; language scan performed |
| Separate quiz deliverable | Retained course summary | Two questions remain in KAHOOT.md, not substituted for handbook content |
| Group approval and submission | Group task sheet | Still pending; generating or publishing files does not submit them |
| Instructor-specific mandatory headings, scoring and formatting | Original course files missing | Unverified; compare against originals before submission |

## Teaching-quality checks and improvements

These are editorial and technical checks, not invented instructor requirements.

| Item | Previous version | Revision |
| --- | --- | --- |
| Problem and applications | CSP, maps and queens explained | Explicit inputs, outputs, binary modeling and scheduling example |
| Core procedure | Shorthand recursion and inference | Named arguments, returned assignment, singleton restriction and disabled-inference behavior |
| Worked example | Propagation chain only | Complete failed branch, restoration and successful alternative, plus FC versus MAC chain |
| Abbreviations | Several not expanded | MRV, LCV, FC and MAC expanded in surrounding prose |
| Correctness | Completeness mentioned briefly | Soundness, safe pruning and completeness explained separately |
| Complexity | Search and AC-3 time only | Model assumptions, repeated MAC cost and auxiliary space added |
| Limits | Triangle counterexample included | Retained, with explicit warning that timeouts are incomplete observations |
| Verification and references | Known answers and links included | Known answers retained; references use IEEE numbering and online/software entries; project source is linked at v1.0.0 |

The two-page PDF is the page-limited handout. This review record is supporting
repository documentation, not an extra page of the handbook. The frozen v1.0.0
release and measured experiments are unchanged by this documentation revision.

## Citation and algorithm presentation

Reference entries follow the online-source and software patterns in the
[IEEE Reference Guide](https://journals.ieeeauthorcenter.ieee.org/wp-content/uploads/sites/7/IEEE_Reference_Guide.pdf).
Citations appear as bracketed numbers in order of first mention. The PDF uses
hanging reference numbers and includes verified author information, source titles,
access dates and URLs. The project software entry specifies v1.0.0 and identifies
the repository as private. Algorithm 1 is numbered project pseudocode, not a
verbatim reproduction of the external implementation. Its implementation reference
is the versioned solver entry [3]. The numbered, ruled listing is a presentation
choice; it does not claim that every IEEE venue mandates one pseudocode layout.
