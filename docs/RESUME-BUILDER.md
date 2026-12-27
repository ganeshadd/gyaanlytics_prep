# Resume builder

Learners enter their career profile once, either by hand or by uploading their current resume. Then they paste a job description and get a resume tailored to it. It shows a match score, ATS checks and a list of anything to check before sending. They can download it as Word or save it as a PDF, and start an Interview Coach chat about the same job.

## Design choices

| Question | Chosen | Not chosen, and why |
|---|---|---|
| PDF | The browser's "Save as PDF" from a print-ready page | Headless Chrome or LaTeX on the server: hundreds of MB, slow, and a security surface |
| Word | python-docx, already used to read uploads | — |
| Layout | One column, standard headings, no tables, columns, icons, headers or text boxes | Designer templates: ATS software often reads columns and tables in the wrong order |
| What the AI produces | Structured JSON: headline, summary, skill order, bullets per job | Free text: inconsistent layout, and impossible to check |
| Honesty | Titles, employers, dates and education always come from the profile. Skills are only reordered. JD keywords and figures that the profile doesn't contain are flagged | Trusting the model. Small models add the job's keywords to look like a match, and learners get caught in interviews |
| Match score | Calculated by the app from the JD's keywords. Required ones count double, and only keywords the profile supports count | Asking the AI for a score: it costs credits, changes between runs and is easy to inflate |
| Keywords | The AI lists the JD's requirements, and the app keeps only those that really appear in the JD. Demo mode uses a built-in list of about 150 skills | — |
| Privacy | Name, email, phone, city, links, job locations and project links never reach the AI. Uploaded resumes have them removed on the server first | Sending everything, which would break the privacy page's promise |
| Processing | Two AI calls in one request, about 10–30 seconds | A job queue and polling. More moving parts, for a wait people accept with a progress message |
| Plan access and style | An assistant of kind "resume", edited in Administration > Assistants. Plan access goes by tier | A separate settings screen |

## Cost

Each resume makes two calls: reading the job description, then writing the resume. They use about 4,000–6,000 tokens read and 1,000–2,000 written. At DeepInfra's Qwen 3.5 9B prices that's under ₹0.10 a resume. Learners pay in credits, at the model's credit rates, so it's about 10–15 credits by default. Importing a resume is one more call. Editing and re-checking a resume use no AI and are free.

## Limits

- 30 resumes a day and 4 a minute per learner. 10 imports a day.
- 50 saved resumes per learner, and job descriptions of 80–15,000 characters.
- One AI job at a time per learner, shared with chat.
- Every request has a time limit. Credits are held before the calls start, and anything unused is returned, including when a call fails.

## What it doesn't do

- It can't read scanned images. Learners whose resume is a photo or scan fill in the profile by hand.
- The match score measures keywords, not suitability. The page says so, and the Interview Coach is the next step.
- It doesn't fill in application forms or apply to jobs.

## Changing it

- **Writing style:** Administration > Assistants > Resume Builder > Instructions. Publish a new version, the same as for any assistant.
- **Who can use it:** set its tier in the assistant's Details. Tier 0 means every plan, including Free.
- **Switch it off:** untick it in Details. The Resume page then says it's switched off.
- **Output format and honesty rules:** these live in `backend/app/resume.py`, so they can't be removed from the admin screen by mistake.
