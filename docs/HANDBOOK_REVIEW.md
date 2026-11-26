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

## Typography and page layout

The PDF now uses the IEEEtran conference document class with two columns,
10-point Times-family body text, justified paragraphs and first-line indentation.
Main sections use Roman numerals and centered small capitals. References use the
class's smaller type and hanging numbers. Mathematical variables, sets, arrows
and exponents are typeset as mathematics. Citations stay with the preceding word
and appear before sentence punctuation. Table I uses a numbered caption and
horizontal rules.

The long compound term "consistency-routine" permits syllable breaks around its
explicit hyphen to prevent excessive word spacing in the narrow body columns.

The title and author names are centered. The extra second-page
title and the footer label are absent. Page numbers remain for group review.
The document retains the teaching-handout structure; the template supplies its
typography, not an additional instructor requirement.

The editable print source is [HANDBOOK.tex](HANDBOOK.tex). To rebuild the PDF with
Tectonic, run `tectonic docs/HANDBOOK.tex` from the repository root. The Markdown
version remains the convenient reading copy. Keep its wording and the print
source synchronized when making later edits.

## Editorial review

The review covered every section, the algorithm, table and references, while
excluding the title and author names. The register is a concise academic teaching
handout. The revision changes three section headings, seven prose paragraphs and
one table cell. It replaces conversational wording and fragmentary lead-ins,
connects procedural sentences, separates the search-tree bound from per-node
costs, and specifies which neighbors the degree heuristic prioritizes.

The editorial comparison preserves every numeric token, mathematical expression,
citation, reference entry and line of Markdown pseudocode. It also preserves the
paragraph count and section order. No result, source or empirical claim was added.
The timeout qualification, conditional correctness argument, warning about
heuristic performance, and distinction between illustrative traces and measured
timings remain. Known solution counts are still verification targets.

## Shared author affiliation

All four named authors share one centered affiliation block, following the
IEEE conference template convention for authors from the same organization.
Their names and order remain as supplied. The block identifies Northeastern
University Oakland and includes 5000 MacArthur Boulevard, Oakland,
CA 94613, USA. The address matches the university's
[official campus contact page](https://oakland.northeastern.edu/about/contact-us/).

The title is "Constraint Satisfaction with Backtracking (Draft)" as requested for
the group review copy.
The shared affiliation identifies the authors' institution; it does not assign
contribution percentages or designate a corresponding author.
