# RunItBack

## Setup

## Agents

## Workflow

PR #35 started with feedback from four earlier Insights PRs. Linh used ChatGPT to help refactor how Insights reads active expenses and update the test fixtures. She reviewed the changes locally before pushing. The PR also added regression tests and fixed how the dashboard handles invalid responses and displays dollar amounts. Brian reviewed the changes independently, ran focused tests himself, and approved the PR before it was merged. [Insights PR #35](https://github.com/software-students-fall2026/final-project-runitback/pull/35)

## Skills, hooks, and integrations

## Guardrails

## Key decisions

## Supervision in practice

## Evaluation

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
