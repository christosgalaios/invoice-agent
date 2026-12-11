# 0005. No key means replay, not a fake

**Status:** accepted, 11 December 2026

## Context
Each user brings their own Azure OpenAI key, and none is shipped. A reviewer without one should still see the agent work. CI has no key either.

## Decision
Raw Azure responses for the 12 sample PDFs are recorded in `golden/recorded/` with their deployment, API version and prompt version. With no key set, the agent and `python -m chain.run --replay` feed those responses through the real grounding check, parser, checks and sheet writer. The agent says which mode it is in, in every greeting and every summary.

## Consequences
- `docker compose up` works with no key and no cost, and CI scores every commit against the golden set.
- Replay proves the Python half only. A change to the prompt, schema, model, deployment or API version needs a live run and a new recording.
- Replay only knows the sample PDFs. Any other PDF fails its model step and goes to a person.
