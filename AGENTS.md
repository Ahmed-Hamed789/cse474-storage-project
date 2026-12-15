# Instructions for the coding agent

This repository is a university project (CSE474): a small distributed file storage system with 5 services. The student presents it alone and must be able to explain every part.

## Read first

1. `PLAN.md`: the tasks, interfaces, tests and commands. Follow it in order.
2. `DESIGN.md`: how the system works and why.
3. `CSE474_PROJECT_Final_Individual-2.docx`: the original specification. If documents disagree, this one wins. Point out the conflict before acting on it.

## How to work

- Do one task from `PLAN.md` at a time. Never start the next task until the student says so.
- Follow the steps in order: write the failing tests, see them fail, implement, see them pass.
- Never weaken, skip or delete a test to make it pass.
- Tick each step's checkbox in `PLAN.md` when it is really done.
- Commit and push at the end of each task, with the commit message given in the plan.
- If a step cannot work as written, stop and explain. Do not silently change the design.

## After each task

Tell the student, in simple words:

1. What was built and how it works.
2. Which tests ran and their actual results.
3. Three questions an examiner might ask about it, with short answers.

## Rules

- Build only what the specification asks for. No frontend, extra services, extra endpoints or extra database columns.
- Follow "Global Constraints" in `PLAN.md` for every task.
- Never commit real passwords, tokens or keys.
- Commands run in a GitHub Codespace (Linux). Docker and Minikube run there too.

