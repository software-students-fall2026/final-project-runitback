# RunItBack

## Setup

## Agents

## Workflow

## Skills, hooks, and integrations

## Guardrails

## Key decisions

## Supervision in practice

## Evaluation

## Insights

## Individual reflections

### Theo Goldstine

Working with agents in Codex is definitely a new type of experience.
It’s also clear that, in many ways, it’s more work than prior ways of
doing software engineering. It allowed me to think more ambitiously in
terms of what I was able to achieve.

I supervised my agents and made high-level strategic decisions about
what I wanted the product to look like. My main process was to
parallelize the work across subagents, review and change their plans
as necessary, and then have them work in tandem. I reviewed their work
as needed until they reached checkpoints, where I was able to approve
or tweak their work. At the end, I was able to review the work and
decide what should stay and what should go before committing and
opening PRs.

### Mihir Ganesan

Codex was new to me, but I had already done some vibe coding at
hackathons. The biggest challenge for me was managing multiple subagents,
each with its own task, while coordinating with teammates who were
running their own agents.

Sometimes my agents would keep working on the same branch or adding
features to the same PR unless I explicitly told them to switch. Next
time, I’d write more comprehensive prompts that spell out the software
engineering practices I want the agents to follow, especially when to
start a new branch and open a separate PR.

### Brian

### Yash

I mostly let the agent handle implementation and testing once I had a
clear idea of what needed to be built. I planned to read through each
major change before it was pushed, although I only reviewed the shared
header afterward. I made the decisions about which private details to
mask in the transcripts and took on Mihir’s login work so I could keep
my own work moving.

One thing that stood out was how much passing tests could hide. I found
the mismatched logos by clicking through the app after every test had
passed. Brian also found two bugs after 911 tests had passed, including
one that could have joined someone to the wrong group. That made me much
less comfortable treating a passing test suite as proof that a feature
was working correctly.

Deadline day was difficult because my progress depended on four other
people’s branches being ready and working together. Even if everyone’s
individual changes worked, integrating them could still introduce
problems. Next time, I’d merge and test together earlier, review shared
components before they’re pushed, and click through the main user flows
myself. I also suggested ownership transfer and a settle-up prompt but
left both for later. I’d make those scope decisions earlier so we had
more time to prioritize them.

### Linh
