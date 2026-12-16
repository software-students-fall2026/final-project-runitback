# RunItBack

## Setup

For our setup, most of the team gravitated toward OpenAI’s Codex ecosystem, with a mix of Claude Code and ChatGPT depending on what everyone was already comfortable with and how they liked to organize their agents.

**Brian** went with OpenAI Codex (GPT-6.3-Astra) mostly because he’s been using OpenAI tools since GPT-3 and likes how well they handle long-context conversations. Rather than spinning up a bunch of agents, he kept things simple with two separate sessions, one for implementation and one for code reviews.

**Mihir** leaned on Codex CLI (GPT-6 and GPT-6.3-Astra), drawing from his previous vibe coding experience at hackathons. He took a more multi-agent approach, using a coordinator to manage specialized subagents for implementation, testing, and reviews.

**Theo** also used OpenAI Codex (GPT-6.3-Astra) and parallelized his work across subagents, though he stayed closely involved by reviewing plans upfront and setting approval checkpoints along the way.

Outside of the pure Codex setups, **Yash** used Claude Code (Claude Opus 5.5), delegating the hands-on implementation and testing to the agent while he focused on directing product decisions and pulling everyone’s work together.

**Linh** split her workflow between Codex CLI and ChatGPT, using Codex for the actual implementation and testing while relying on ChatGPT for guidance, error recovery, and code review.

### Subscription plans

| Team member | Product | Plan evidence | Estimated monthly cost (USD) |
| --- | --- | --- | ---: |
| Brian | Codex | [`pro`](transcripts/BrianDai22/codex/) | $100–$500 |
| Mihir | Codex | [`plus`](transcripts/mihirgan06/codex/) | $20 |
| Theo | Codex | [`prolite`](transcripts/theoegoldstine/codex/) | $100 assumed |
| Yash | Claude Code | [Claude Pro](https://claude.com/pricing), inferred from the reported $20 monthly price | $20 |
| Linh | Codex and ChatGPT | [`plus`](transcripts/katiettran/codex/) | $20 |

The Codex labels come from the `plan_type` field in each member’s session logs. [Plus](https://help.openai.com/en/articles/6950777-what-is-chatgpt-plus) includes Codex, so Linh’s account counts once. The estimate uses the lowest [Pro price](https://help.openai.com/en/articles/9793128-about-chatgpt-pro-tiers) for `prolite` and the published range for `pro` because the labels do not specify a billing amount.

## Agents

**Mihir Ganesan**

I assigned different tasks to different agents, including writing code, creating pull requests, and reviewing code. Splitting up the work this way allowed the agents to work concurrently.

| Supervisor and agent | Responsibility | Model | Tools and permissions | Definition or evidence |
|---|---|---|---|---|
| Mihir · Coordinator | Review proposals, apply changes, and prepare PRs | GPT-6 | Managed workspace, Git, and GitHub CLI | [Role definitions](https://github.com/software-students-fall2026/final-project-runitback/blob/7978b43f0de1d3f04865bad33e9f2e2bbfa10fa1/ai/mihirgan06/agents.md) |
| Mihir · Authentication engineer | Propose Flask routes, forms, and account interfaces | GPT-6.3-Astra | Restricted Codex CLI, supplied contract only | [Role definitions](https://github.com/software-students-fall2026/final-project-runitback/blob/7978b43f0de1d3f04865bad33e9f2e2bbfa10fa1/ai/mihirgan06/agents.md) |
| Mihir · Test engineer | Design independent pytest cases for account behavior | GPT-6.3-Astra | Restricted Codex CLI, no shell or file edits | [Role definitions](https://github.com/software-students-fall2026/final-project-runitback/blob/7978b43f0de1d3f04865bad33e9f2e2bbfa10fa1/ai/mihirgan06/agents.md) |
| Mihir · Deployment engineer | Prepare the web Dockerfile and CI workflow | GPT-6.3-Astra | Restricted Codex CLI, no deployment credentials | [Role definitions](https://github.com/software-students-fall2026/final-project-runitback/blob/7978b43f0de1d3f04865bad33e9f2e2bbfa10fa1/ai/mihirgan06/agents.md) |
| Mihir · Initial and follow-up reviewers | Check sessions, invitations, tests, and release behavior | GPT-6.3-Astra | Read-only code snapshots, no tool calls | [Role definitions](https://github.com/software-students-fall2026/final-project-runitback/blob/7978b43f0de1d3f04865bad33e9f2e2bbfa10fa1/ai/mihirgan06/agents.md) |
| Brian · Implementation | Build the shared Flask and MongoDB foundation and expense features | GPT-6.3-Astra | Codex and Git. Recorded sessions included workspace-write and full access. | [Sessions](https://github.com/software-students-fall2026/final-project-runitback/tree/7978b43f0de1d3f04865bad33e9f2e2bbfa10fa1/ai/transcripts/BrianDai22) |
| Brian · Review | Reproduce failures and review teammates’ changes separately | GPT-6.3-Astra | Codex, local tests, and GitHub reviews | [Review of #28](https://github.com/software-students-fall2026/final-project-runitback/pull/28#pullrequestreview-6374602790) |
| Theo · Implementation, testing, and review | Build balances, repayments, and the API pipeline | GPT-6.3-Astra | Codex, terminal, and subagent tools in workspace-write sessions | [Sessions](https://github.com/software-students-fall2026/final-project-runitback/tree/7978b43f0de1d3f04865bad33e9f2e2bbfa10fa1/ai/transcripts/theoegoldstine) |
| Yash · Implementation and integration | Build groups and invitations and integrate the application | Claude Opus 5.5 | Claude Code, Bash, file reads, and Git worktrees | [Sessions](https://github.com/software-students-fall2026/final-project-runitback/tree/7978b43f0de1d3f04865bad33e9f2e2bbfa10fa1/ai/transcripts/yash-pandya9798) |
| Linh · Implementation and testing | Build and test Insights calculations, endpoints, and dashboard | GPT-5.6-Terra | Codex CLI with workspace-write access | [Sessions](https://github.com/software-students-fall2026/final-project-runitback/tree/7978b43f0de1d3f04865bad33e9f2e2bbfa10fa1/ai/transcripts/katiettran) |
| Linh · Guidance and review | Troubleshoot and review implementation choices | ChatGPT, model unspecified | Chat guidance | [Insights PR](https://github.com/software-students-fall2026/final-project-runitback/pull/11) |

The links point to recorded sessions or reviews where no separate agent definition was available.

## Workflow

PR #35 started with feedback from four earlier Insights PRs. Linh used ChatGPT to help refactor how Insights reads active expenses and update the test fixtures. She reviewed the changes locally before pushing. The PR also added regression tests and fixed how the dashboard handles invalid responses and displays dollar amounts. Brian reviewed the changes independently, ran focused tests himself, and approved the PR before it was merged. [Insights PR #35](https://github.com/software-students-fall2026/final-project-runitback/pull/35)

## Skills, hooks, and integrations

**Mihir Ganesan**

I had to learn how to install and configure the transcript hooks, which was initially frustrating because I was unfamiliar with the setup process. However, I found the idea of automatically documenting AI interactions valuable for maintaining transparency and accountability.

Git safeguards and automated tests were also useful for preventing unintended changes and catching errors early. Although the initial setup required additional effort, I think these practices are worthwhile because they improve code reliability and make AI-assisted development more structured and manageable.

| Tool or hook | Purpose |
|---|---|
| [Codex](https://github.com/software-students-fall2026/final-project-runitback/blob/7978b43f0de1d3f04865bad33e9f2e2bbfa10fa1/.codex/hooks.json) · [Claude Code](https://github.com/software-students-fall2026/final-project-runitback/blob/7978b43f0de1d3f04865bad33e9f2e2bbfa10fa1/.claude/settings.json) · [Transcript recorder](https://github.com/software-students-fall2026/final-project-runitback/blob/7978b43f0de1d3f04865bad33e9f2e2bbfa10fa1/.automations/save-transcript.py) | Save conversations and metadata when the agent stops or the session ends. |
| [Commit message](https://github.com/software-students-fall2026/final-project-runitback/blob/7978b43f0de1d3f04865bad33e9f2e2bbfa10fa1/.githooks/commit-msg) · [Pre-rebase](https://github.com/software-students-fall2026/final-project-runitback/blob/7978b43f0de1d3f04865bad33e9f2e2bbfa10fa1/.githooks/pre-rebase) | Require single-line commit messages and block rebasing. |
| [Pre-push](https://github.com/software-students-fall2026/final-project-runitback/blob/7978b43f0de1d3f04865bad33e9f2e2bbfa10fa1/.githooks/pre-push) · [Privacy review](https://github.com/software-students-fall2026/final-project-runitback/blob/7978b43f0de1d3f04865bad33e9f2e2bbfa10fa1/.githooks/privacy-review.py) | Reject direct pushes to main and master, check outgoing transcript versions, and require confirmation of the reviewed commit. |
| [GitHub event logger](https://github.com/software-students-fall2026/final-project-runitback/blob/7978b43f0de1d3f04865bad33e9f2e2bbfa10fa1/.github/workflows/event-logger.yml) | Record project activity for the instructor. |
| [Web CI](https://github.com/software-students-fall2026/final-project-runitback/blob/7978b43f0de1d3f04865bad33e9f2e2bbfa10fa1/.github/workflows/web-ci-cd.yml) · [API CI](https://github.com/software-students-fall2026/final-project-runitback/blob/7978b43f0de1d3f04865bad33e9f2e2bbfa10fa1/.github/workflows/api.yml) | Run Black, Pylint, pytest, coverage checks, and container tests for each subsystem. |
| [Docker Compose](https://github.com/software-students-fall2026/final-project-runitback/blob/7978b43f0de1d3f04865bad33e9f2e2bbfa10fa1/docker-compose.yml) | Run the web app, API, and MongoDB together for integration tests. |

## Guardrails

Keeping five different people’s agents aligned with course conventions while making sure no sensitive data leaked and nothing broke took a mix of repo-level rules, peer audits, and a lot of manual oversight.

Brian kicked things off by setting up repository-specific agent instructions and Git safeguards, including blocking direct pushes to `main` and `master` and requiring explicit approval before pushing anything. He also added transcript privacy screening and went back to review historical transcript versions.

In practice, though, we quickly saw that guardrails aren’t “set it and forget it.” Brian realized that the credential restrictions weren’t consistently activating in fresh Desktop sessions, and Mihir, who was running separate agents for implementation, testing, and independent reviews, spotted additional gaps in Brian’s original Git restrictions and privacy checks. Brian tightened up the safeguards after Mihir’s review, and Theo pulled those updated protections from Brian’s setup branch.

Mihir also ran into a classic agent headache where his agents kept committing to existing branches when they were supposed to open separate PRs, which made it obvious that we needed much more explicit branching instructions.

Beyond the automated rules, everyone had to stay in the loop to catch the stuff agents miss. Theo made a habit of reviewing agent plans before any code was written, setting up checkpoints to approve or redirect work and personally deciding which changes to keep before committing.

Yash manually sorted through which unrelated private information needed to be masked, reviewed major implementation changes, and manually tested the app himself. That hands-on testing paid off when he caught inconsistent logos that had completely slipped past the automated tests, though he also noted that he ended up reviewing the shared header after it was published rather than beforehand.

Linh took a similar approach, reviewing generated code for redundancy and mistakes and stepping in whenever her agents started overcomplicating simple tasks.

One of the more interesting guardrail moments happened to Linh when Codex flagged the professor’s instruction file as a suspected prompt injection. Instead of overriding the warning or turning off safeguards to push through, she immediately stopped the session and preserved her existing work and transcripts. To be clear, it was a suspected incident rather than a confirmed malicious attack, but it was a good real-world test of respecting the tool’s safety boundaries when dealing with external instruction files.

## Key decisions

Throughout the project, we had to make a bunch of [architectural and product calls](decisions.md) so that five people (and their agents) could build in parallel without breaking the app or creating subtle bugs.

On the foundation side, **Brian** split the architecture into a separate Flask web app, Flask API, and MongoDB instance, tied together with shared API contracts and sample data so everyone’s agents could work off the same source of truth in parallel. For the actual money math, he used integer cents with deterministic remainder distribution instead of floating-point numbers so we wouldn’t run into rounding errors. For the UX, he went with inline expense forms that default to equal splitting to keep things frictionless. And for the Undo feature, instead of hard-deleting expenses right away, he preserved minimal deletion records so that delayed form submissions wouldn’t accidentally recreate an expense that had just been removed.

For authentication, **Mihir** went with standard username-and-password registration rather than third-party auth to keep everything self-contained. He implemented revocable sessions using hashed session tokens and added explicit expiration validation in the code because MongoDB’s automatic cleanup can be delayed. Structurally, he also separated the authentication API, web integration, and deployment responsibilities so each piece stayed clean.

When **Theo** built out balances and repayments, he chose to extend the existing calculation logic rather than duplicating it in another part of the codebase. To keep balances accurate, the system only counts confirmed payments and uses unique repayment IDs to stop duplicate repayments from sneaking through. For database consistency, he opted for MongoDB transactions backed by a replica set instead of separate, independent writes so multi-step updates wouldn’t leave the database in a half-updated state.

**Yash** handled group management and final integration, setting clear permission rules under which any member can rename a group, but only owners can remove members or delete the group. To avoid messy edge cases, members can only leave a group if they have zero outstanding balances and no pending repayments, and invitation codes get rotated automatically after a forced removal. To keep the scope under control, he deliberately deferred ownership transfers and extra settlement prompts so he could focus on consolidating everyone’s work into one functioning app.

Finally, **Linh** built out the Insights feature with monthly, yearly, and all-time filtering, paired with spending-over-time and amount-paid-by-member charts. To keep the numbers consistent with the rest of the app, deleted expenses are excluded from all calculations. She separated the calculation logic, API endpoints, dashboard, and documentation into distinct pieces and proposed better error handling in [PR #35](https://github.com/software-students-fall2026/final-project-runitback/pull/35) so the dashboard behaves gracefully if an API response comes back incomplete or unsuccessful.

## Supervision in practice

**Yash Pandya**

I caught the mismatched logos by clicking through the app after all the tests had passed. Brian also found two bugs reviewing #28 after 911 tests passed, including one that could’ve added someone to the wrong group. These made me realize I needed to check actual user flows and have someone review the changes even when the test suite passed.

I also asked why Linh’s reflection wasn’t going into Mihir’s branch. By then, I’d already merged it into main, so we had to resolve the conflict in #41. Next time, I’d check where each change was going before merging, especially when other people’s branches depend on it.

[Shared header fix](https://github.com/software-students-fall2026/final-project-runitback/commit/32e570e) · [Brian’s review of #28](https://github.com/software-students-fall2026/final-project-runitback/pull/28#pullrequestreview-6374602790) · [Report integration in #41](https://github.com/software-students-fall2026/final-project-runitback/pull/41)

## Evaluation

### Recorded time and estimated cost

| Team member | Recorded activity |
| --- | ---: |
| Brian | 7 h 49 min |
| Mihir | 1 h 22 min |
| Theo | 3 h 48 min |
| Yash | 4 h 41 min |
| Linh | 2 h 06 min |
| **Total** | **19 h 46 min** |

For each person, we sorted unique event timestamps across their [session logs at the report cutoff](https://github.com/software-students-fall2026/final-project-runitback/tree/9fb79be/ai/transcripts) and added gaps of ten minutes or less. This counts simultaneous agents once per person. It includes time agents spent running and misses work away from the tools, so it estimates recorded activity only.

The [subscription estimates](#subscription-plans) total **$260–$660 per month**. All recorded activity fell on December 16 UTC. Allocating one day of a 31-day month to the project gives **about $8.39–$21.29** across the team. This allocation excludes taxes and any extra usage charges. The logs do not establish how much anyone paid specifically for RunItBack.

### Implementation quality

The agent helped with the refactor, but getting the calculation right was only part of the work. The dashboard also needed to handle invalid responses and display money without floating-point rounding. Brian personally verified 61 focused tests, 15 shared-query checks, and eight membership scenarios. The membership scenarios used simulated database operations. Brian also reported that Codex ran the full suite and all 958 tests passed. The PR discussion doesn’t record time spent or AI costs. [Verification on PR #35](https://github.com/software-students-fall2026/final-project-runitback/pull/35#pullrequestreview-6376546700)

## Insights

One lesson from the Insights work was how easily the review could have stopped at the API. The API can return the right totals while the dashboard still displays an amount incorrectly or handles an error poorly. Next time, we should write down a few end-to-end checks before asking an agent to make changes. Our $90 dinner example is a good one: check what the dashboard shows before repayment, confirm the repayment, then check that balances reach zero while total spending stays at $90. That gives the developer and the reviewer the same concrete result to check. [RunItBack demo steps](https://github.com/software-students-fall2026/final-project-runitback#start-all-three-services)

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

1. My role and responsibilities

My role in the project encapsulated many things. In the beginning, I was essentially the group lead and orchestrator/coordinator. I planned out the whole project E2E, from ideating on the idea of the project to mapping out the architecture of the web app to formulating a dependency map and a plan. I did this so everyone owned an independent section of the codebase and as much work as possible could be done in parallel, so nobody had to be blocked by another person for the code they had to complete. I also worked on a prompt that my teammates could send to their agent to onboard them to the specific project details and what they had to complete. I made the prompt interactive so they would send the prompt, and the agent would ask them for their name and give them specific information based on which parts of the codebase they had to do and own. Along with this, I also kept all of my teammates on top of their work with reminders and deadlines so everything regarding our project could get done.

Specifically for the parts of the codebase I owned as the lead, most of the things I worked on were the foundational parts of the code that my teammates would eventually build on and, at the end, connect to in order to end up with a fully working web app. This included making the shared Flask web, API, and MongoDB architecture. Then I made the Docker Compose schema, API contracts, and shared sample data so everyone’s agent could agree on a source of truth. Then I worked on specific backbone calculations for expenses, along with storage, editing, deletion, and Undo in MongoDB. Aside from my own implementation, I also reviewed PRs.

To complete my responsibilities, instead of burning tokens with “SWARMS SWARMS SWARMS,” like a famous streamer, xQc, once said, I chose to go about this with two sessions, one for implementation and one for PR reviews, since I do not really have infinite money to spend on tokens. I believe that Codex models, especially Astra, are good at long-context conversations and single-threaded development. Therefore, I chose to do two sessions that oversaw specific parts of my responsibility for this project, utilizing the good compaction algorithm that OpenAI developed in order to go forward in the project. I also chose to separate the PR reviews and implementation since I believe these two responsibilities are best handled with separate contexts since they are mutually exclusive in a way. With thorough prompting and an understanding of what Codex was doing and telling me, I could bridge the two sessions if needed.

2. How I supervised my agents

I directed, monitored, and verified my agents’ work throughout development with a very human-in-the-loop process. Working with agents, and especially seeing the benchmarks for hallucination for these new frontier models, I know that even though they may be objectively smarter than me, I still cannot trust their output with just one shot. I personally read through each output from the agent and never took what it said as the truth at first. Of course, I did not memorize everything down to a specific line, but with this method, I was able to always have a high-level idea of what each part of the code was doing, like a state diagram in my own head. To do this, I always required architecture proposals before implementation and rejected overly broad commit groupings so I could read through what files the agent touched and edited and see for myself if everything made sense with the things we learned in class. Along with this, these smaller commits were easier for me to independently test and read through so I knew what the produced code was doing at a high level. In addition, I always requested that the agent give me manual verification tests that I could run on my own and see the output of so I could debug and understand what was happening myself as well.

For the PR-specific side, most of the time I just got my agent to read through the PR and point out the high-level flow of what my teammate was trying to accomplish and give me specific tests and lines to read through myself to pinpoint large issues that needed to be addressed. I then cross-referenced my own reasoning with the agent’s in order to validate its work and my own and then respond to a PR with a fix or an approval.

On a side note, a big thing I had to deal with was that a lot of my personal threads and data were being leaked into the transcript you requested us to attach to our AI development, so I had to filter out personal paths and memories that were being put into that. I will write more on this in the Project 5 feedback form!

3. A specific challenge I encountered

A specific challenge I encountered was implementing a simple Undo button, which created a domino effect of unexpected problems across the entire application. It’s so funny since a simple button like this caused so many problems for our team when it was being implemented. The context is that I wanted to create an Undo button to make splitting expenses more frictionless for users when they mistakenly inputted something that they wanted to redo or just delete. However, this brought in the problem that deleting an expense entirely to undo it meant a delayed submission could accidentally recreate it. So the solution I came to after discussing it with my agent was to create a cache-like record of deleted expenses to prevent duplicate submissions whilst the Undo action was being done. This solution, though, introduced a compatibility issue with Linh’s Insights calculations since her calculations expected every expense record to contain a specific amount, causing the all-time Insights section to crash. This also parlayed into Theo’s balance calculations needing to exclude deleted expenses, which did not match what I was thinking for the solution to the Undo recreation problem. To remedy this, I talked to my teammates offline and also to my agents with the information I got from my teammates. I came to another solution, which was to coordinate a shared filtering approach across Linh’s and Theo’s domains in order to come to a working solution across our database and backend logic.

4. What I learned

I think something huge I noticed, which is probably pretty obvious but not obvious until actually doing it correctly, is the speed at which multiple agents could develop. I was able to go from ideating to creating in such a short time span due to the fact that my attention could easily be organized by these agents for multiple features at the same time. This helped me a lot when having to balance my own responsibilities whilst also coordinating my team’s responsibilities and their agents. I think something that is quite overlooked is that not only do you need to provide context to your teammate, but you also need to provide it to their agents, who will inevitably require what you told them but in a way that agents can digest. I felt that my role was more like that of an engineering manager instead of a standalone engineer. A lot of what I was doing was overseeing the flow of my team so things would not be done repetitively by agents. A prime example of this happening due to miscommunication or just poor wording, forgetting that a teammate I had to oversee was also an agent prone to overcomplicating things, was with Mihir’s auth system. I wrote that in my foundation code I was going to define a /health endpoint for our API schema, but since agents are complex and like to do things outside of their own responsibilities without the user’s notice, Mihir’s agent also created the same endpoint, leading to redundant work. This happened near the beginning of the project, so it was easy to find a solution to, but this brought to light the team + their agent idea I mentioned before and the context slipping from person to person to agent. Along with this, this also shows how, with speed, attention is easily lost, and so is detail. Speed comes with things getting done but can also come with a lot of repetitiveness if communication is not pristine or very clearly thought out.

Another thing I noticed is something I mentioned earlier in this reflection, which was that many agents made different assumptions about auth, DB structures, and shared interfaces. This was something that was hard to control but manageable. This meant that each person’s agent had a completely different perspective on the same codebase, and I had to really think about how to make things deterministic in the sense that everyone was on the same page, including their agents, since if their agents were wrong, they were also going to have the wrong perception. This also ties back to my first point about communication and context, which is super important.

In the end, I think using AI changed my software engineering skills to soft skills over hard skills. What does this mean, though? This means I think communication and articulating thoughts in a very clear and non-ambiguous way are going to be what separates a good engineer from a bad engineer in this agentic era. I think anyone is able to vibe code something up now, but when you introduce multiple agents and teammates, it really becomes a question of who can manage and coordinate these multiple perspectives and potential liabilities (haha) in the best and most optimal way. I used to think that in the agentic era, it was about who had the most domain knowledge and hard-to-build skills, but now the agents can just learn it online or just figure it out themselves, like NP = P. However, what they can never learn is how to communicate correctly with people from different backgrounds and perspectives and understand the words and framing they need to come from so people completely unique from each other can all come to the same conclusion and the same beautiful creation.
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

I was responsible for developing the Insights feature, including spending calculations, API endpoints, the dashboard, filtering options, and associated tests.

When supervising AI agents, I read through their work to prevent redundancy and identify mistakes. The agents occasionally made errors that required me to intervene. One of my biggest frustrations was their tendency to overcomplicate relatively simple tasks, creating unnecessary work and requiring additional supervision.

This experience taught me not to overestimate AI's capabilities or assume that its decisions are always correct. In future projects, I plan to break tasks into smaller, more manageable chunks with clearly defined requirements. I believe this would make supervising agents easier and prevent unnecessary complications.
