---
chapter: 2
title: "Split votes: when two candidates tie"
description: "A chapter-grade walk through a Raft split vote: five servers, two candidates, one term, and the randomized timer that ends the tie."
layer: "2 of 4"
read_minutes: 16
math: false
scripts: []
sources:
  - id: "1"
    title: "Primary source"
    body: "Diego Ongaro and John Ousterhout, *In Search of an Understandable Consensus Algorithm*, USENIX ATC 2014, sections 5.2 and 5.6. The election trace and the timing inequality in this chapter follow that text."
  - id: "2"
    title: "Timing budget"
    body: "Section 5.6 of the Raft paper states the timing requirement as broadcastTime << electionTimeout << MTBF and explains why each gap must hold."
sidenotes:
  - cite: "1"
    title: "Primary source"
    body: "Diego Ongaro and John Ousterhout, *In Search of an Understandable Consensus Algorithm*, USENIX ATC 2014, sections 5.2 and 5.6. The election trace and the timing inequality in this chapter follow that text."
  - term: "term"
    cite: "1"
    title: "Term"
    body: "A term is a logical clock. A server stores the highest term it has seen, and it will not grant a vote to a candidate from an older term."
  - term: "election timeout"
    cite: "1"
    title: "Election timeout"
    body: "150 to 300 ms is the paper's worked range. The right range for a real deployment is several round trips wide, measured on the slowest path between any two voters."
  - term: "quorum"
    title: "Worked quorum"
    body: "Five servers need three votes. With C dead, the four survivors must produce three, so a second slow or unreachable voter is enough to hold the election."
  - id: "source-1"
    title: "Source map"
    body: "Section 5.2 covers election mechanics and split votes. Section 5.6 covers timing. The stepper in this chapter is a hand-worked trace, not a capture from a running cluster."
---

At 14:02:07 a five-server cluster loses server C to a dead disk. Two seconds later, A and B both decide the leader is gone. Both ask for votes. Both collect two. The cluster has no leader, no data loss, and no progress until a timer fires again.

## Two candidates, one term

Five servers, named A through E, agree that C is the leader. Every follower holds a {term}`election timeout` drawn at random from 150 to 300 milliseconds[^1]. Every heartbeat resets that timer. As long as C keeps talking, nobody campaigns.

C dies at t = 0. The last heartbeat is already in flight, so the timers start counting from the same moment. A drew 187 ms. B drew 191 ms. The two draws differ by 4 ms, which is smaller than one network round trip on a busy rack.

A wakes first. It increments the {term}`term` to 7, votes for itself, and sends `RequestVote` to B, C, D, and E. C is dead, so three requests matter. A needs a {term}`quorum` of three votes. It already has one.

::::stepper Trace: one split vote | fig: FIG 2.1 | caption: Split vote in a five-server cluster. One dead server leaves four voters, so three votes are still required. Numbers are a worked example, not defaults.
:::step The timers start
<svg class="diagram" viewBox="0 0 720 232" role="img" aria-labelledby="fig-trace-1">
  <title id="fig-trace-1">Five lifelines after the last heartbeat. A, B, D and E each draw a different timeout; C is down.</title>
  <line class="d-line" x1="72" y1="36" x2="700" y2="36"/>
  <line class="d-line" x1="72" y1="76" x2="700" y2="76"/>
  <line class="d-line" x1="72" y1="116" x2="700" y2="116"/>
  <line class="d-line" x1="72" y1="156" x2="700" y2="156"/>
  <line class="d-line" x1="72" y1="196" x2="700" y2="196"/>
  <text class="d-label-strong" x="24" y="40">A</text>
  <text class="d-label-strong" x="24" y="80">B</text>
  <text class="d-label-strong" x="24" y="120">C</text>
  <text class="d-label-strong" x="24" y="160">D</text>
  <text class="d-label-strong" x="24" y="200">E</text>
  <line class="d-line-strong" x1="72" y1="20" x2="72" y2="214"/>
  <text class="d-label" x="78" y="18">last heartbeat · t = 0</text>
  <line class="d-accent" x1="72" y1="36" x2="262" y2="36"/>
  <line class="d-accent" x1="262" y1="28" x2="262" y2="44"/>
  <text class="d-label" x="270" y="33">187 ms</text>
  <line class="d-accent" x1="72" y1="76" x2="268" y2="76"/>
  <line class="d-accent" x1="268" y1="68" x2="268" y2="84"/>
  <text class="d-label" x="276" y="73">191 ms</text>
  <line class="d-accent" x1="72" y1="156" x2="330" y2="156"/>
  <line class="d-accent" x1="330" y1="148" x2="330" y2="164"/>
  <text class="d-label" x="338" y="153">232 ms</text>
  <line class="d-accent" x1="72" y1="196" x2="420" y2="196"/>
  <line class="d-accent" x1="420" y1="188" x2="420" y2="204"/>
  <text class="d-label" x="428" y="193">281 ms</text>
  <line class="d-line" x1="96" y1="116" x2="700" y2="116" stroke-dasharray="4 5"/>
  <path class="d-accent" d="M104 110l12 12M116 110l-12 12"/>
  <text class="d-label" x="126" y="120">disk failure, no replies</text>
</svg>

Each follower draws its own timeout. Those four numbers are the whole reason this election has a chance to resolve, and the 4 ms gap between A and B is the reason it may not.
:::
:::step A campaigns in term 7
<svg class="diagram" viewBox="0 0 720 232" role="img" aria-labelledby="fig-trace-2">
  <title id="fig-trace-2">A times out at 187 ms, becomes a candidate in term 7, and sends RequestVote to B, D and E.</title>
  <line class="d-line" x1="72" y1="36" x2="700" y2="36"/>
  <line class="d-line" x1="72" y1="76" x2="700" y2="76"/>
  <line class="d-line" x1="72" y1="156" x2="700" y2="156"/>
  <line class="d-line" x1="72" y1="196" x2="700" y2="196"/>
  <line class="d-line" x1="96" y1="116" x2="700" y2="116" stroke-dasharray="4 5"/>
  <text class="d-label" x="126" y="120">C down · no replies</text>
  <text class="d-label-strong" x="24" y="40">A</text>
  <text class="d-label-strong" x="24" y="80">B</text>
  <text class="d-label-strong" x="24" y="160">D</text>
  <text class="d-label-strong" x="24" y="200">E</text>
  <rect class="d-node-fault" x="250" y="22" width="168" height="28" rx="2"/>
  <text x="262" y="40">candidate · term 7</text>
  <line class="d-accent" x1="402" y1="36" x2="454" y2="72"/>
  <line class="d-accent" x1="402" y1="36" x2="480" y2="152"/>
  <line class="d-accent" x1="402" y1="36" x2="500" y2="192"/>
  <text class="d-label" x="418" y="64">RequestVote</text>
  <text class="d-label" x="462" y="140">RequestVote</text>
  <text class="d-label" x="480" y="186">RequestVote</text>
  <text class="d-label" x="566" y="80">one round trip later</text>
</svg>

A votes for itself, so it holds 1 of the 3 votes it needs. The requests cross the rack in parallel; C never answers.
:::
:::step B wakes 4 ms later
<svg class="diagram" viewBox="0 0 720 232" role="img" aria-labelledby="fig-trace-3">
  <title id="fig-trace-3">B times out before A's RequestVote is processed, so B also campaigns in term 7.</title>
  <line class="d-line" x1="72" y1="36" x2="700" y2="36"/>
  <line class="d-line" x1="72" y1="76" x2="700" y2="76"/>
  <line class="d-line" x1="72" y1="156" x2="700" y2="156"/>
  <line class="d-line" x1="72" y1="196" x2="700" y2="196"/>
  <line class="d-line" x1="96" y1="116" x2="700" y2="116" stroke-dasharray="4 5"/>
  <text class="d-label" x="126" y="120">C down · no replies</text>
  <text class="d-label-strong" x="24" y="40">A</text>
  <text class="d-label-strong" x="24" y="80">B</text>
  <text class="d-label-strong" x="24" y="160">D</text>
  <text class="d-label-strong" x="24" y="200">E</text>
  <rect class="d-node-fault" x="250" y="22" width="168" height="28" rx="2"/>
  <text x="262" y="40">candidate · term 7</text>
  <rect class="d-node-fault" x="290" y="62" width="168" height="28" rx="2"/>
  <text x="302" y="80">candidate · term 7</text>
  <line class="d-accent" x1="442" y1="76" x2="480" y2="40"/>
  <text class="d-label" x="486" y="56">RequestVote</text>
  <line class="d-accent" x1="442" y1="76" x2="510" y2="152"/>
  <text class="d-label" x="516" y="146">RequestVote</text>
  <line class="d-accent" x1="442" y1="76" x2="520" y2="192"/>
  <text class="d-label" x="528" y="188">RequestVote</text>
  <text class="d-label" x="690" y="110" text-anchor="end">two candidates, same term</text>
</svg>

B's timer had 4 ms left. It expires while A's request is still in the network queue, so B has already voted for itself when the request lands. B refuses A's vote.
:::
:::step Two votes each, no leader
<svg class="diagram" viewBox="0 0 720 232" role="img" aria-labelledby="fig-trace-4">
  <title id="fig-trace-4">D votes for A and E votes for B. Two votes each, short of the quorum of three.</title>
  <line class="d-line" x1="72" y1="36" x2="700" y2="36"/>
  <line class="d-line" x1="72" y1="76" x2="700" y2="76"/>
  <line class="d-line" x1="72" y1="156" x2="700" y2="156"/>
  <line class="d-line" x1="72" y1="196" x2="700" y2="196"/>
  <line class="d-line" x1="96" y1="116" x2="700" y2="116" stroke-dasharray="4 5"/>
  <text class="d-label" x="126" y="120">C down · no replies</text>
  <text class="d-label-strong" x="24" y="40">A</text>
  <text class="d-label-strong" x="24" y="80">B</text>
  <text class="d-label-strong" x="24" y="160">D</text>
  <text class="d-label-strong" x="24" y="200">E</text>
  <rect class="d-node-warn" x="250" y="22" width="96" height="28" rx="2"/>
  <text x="262" y="40">2 votes</text>
  <rect class="d-node-warn" x="290" y="62" width="96" height="28" rx="2"/>
  <text x="302" y="80">2 votes</text>
  <line class="d-flow" x1="470" y1="152" x2="356" y2="52"/>
  <text class="d-label" x="392" y="132">vote A</text>
  <line class="d-flow" x1="512" y1="192" x2="396" y2="92"/>
  <text class="d-label" x="470" y="176">vote B</text>
  <text class="d-label-strong" x="566" y="40">quorum = 3</text>
  <text class="d-label" x="566" y="58">nobody wins term 7</text>
</svg>

The cluster is safe: two candidates cannot both collect three votes in the same term. It is also stuck. Both candidates wait a fresh, independent draw and try again.
:::
::::

Look at what did *not* happen. Neither candidate broke a rule. A did not steal B's vote, and B did not claim term 7 twice. The election failed because the two candidates split the electorate, not because the protocol was wrong. This failure has a name: {term}`split vote`.

The trace also shows why "just retry" is not enough by itself. When term 7 ends without a leader, nothing in the protocol tells D to prefer A or E to prefer B next time. Every survivor simply waits for its own timer to expire again, and the next election depends entirely on the next set of independent draws. If the draws keep landing within a round trip of each other, the cluster can waste several terms in a row. Safety is never at risk during those wasted terms, because the one-vote-per-term rule still forbids two leaders in any single term, but liveness depends on the draws eventually separating. The next section makes that separation explicit with the role machine and the quorum math.

## Terms, roles, and the majority that matters

Raft keeps one number in front of every decision: the term. A term is a logical clock, not a calendar. Each election starts a new term, and each server votes at most once per term[^1]. Two candidates in term 7 are asking the same four voters for the same single vote, so at most one of them can reach three. That is the safety argument in one sentence, and it holds no matter how many servers are down.

<figure class="breakout">
<svg class="diagram" viewBox="0 0 760 250" role="img" aria-labelledby="fig-states">
  <title id="fig-states">Raft role transitions. A follower becomes a candidate on timeout, a candidate becomes leader on a majority, and any server steps down to follower when it sees a higher term.</title>
  <defs>
    <marker id="arrow-state" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0 0 10 5 0 10z" fill="context-stroke"/>
    </marker>
  </defs>
  <rect class="d-node" x="40" y="96" width="150" height="56" rx="2"/>
  <text x="115" y="128" text-anchor="middle">Follower</text>
  <rect class="d-node-warn" x="305" y="96" width="150" height="56" rx="2"/>
  <text x="380" y="128" text-anchor="middle">Candidate</text>
  <rect class="d-node-ok" x="570" y="96" width="150" height="56" rx="2"/>
  <text x="645" y="128" text-anchor="middle">Leader</text>
  <line class="d-line-strong" x1="190" y1="116" x2="305" y2="116" marker-end="url(#arrow-state)"/>
  <text class="d-label" x="196" y="106">timeout</text>
  <text class="d-label" x="196" y="146">term + 1</text>
  <line class="d-line-strong" x1="455" y1="116" x2="570" y2="116" marker-end="url(#arrow-state)"/>
  <text class="d-label" x="468" y="106">majority</text>
  <text class="d-label" x="468" y="146">of votes</text>
  <path class="d-line" d="M455 140 C395 206 250 206 190 140" marker-end="url(#arrow-state)"/>
  <text class="d-label" x="262" y="200">higher term, or nobody wins</text>
  <path class="d-line" d="M645 152 C610 214 200 222 118 152" marker-end="url(#arrow-state)"/>
  <text class="d-label" x="300" y="234">higher term seen, step down</text>
  <path class="d-line" d="M645 96 C645 44 570 44 570 70" marker-end="url(#arrow-state)"/>
  <text class="d-label" x="690" y="38" text-anchor="end">heartbeat every broadcastTime</text>
  <text class="d-label" x="40" y="40">one term can elect at most one leader</text>
</svg>
<figcaption>
  <span class="fig-id">FIG 2.2</span>
  <span>Roles are a small state machine. Terms are the fence between them: a server that hears a larger term gives up its own claim immediately.</span>
  <span class="scroll-note">Swipe the diagram sideways to follow every transition.</span>
</figcaption>
</figure>

The quorum is a majority of the whole cluster, not of the reachable servers. In a five-server cluster the quorum is three whether five, four, or three servers are alive. That is deliberate: any two majorities overlap, so a new leader always meets at least one voter from the previous election. That overlap is the reason a candidate with an out-of-date log can be blocked even when the old leader has vanished. A majority of voters remember older entries, and at least one of them sits in every winning coalition.

| Servers | Quorum | Failures tolerated | What a split vote costs |
|---|---:|---:|---|
| 3 | 2 | 1 | One more election round, roughly 150 to 300 ms |
| 5 | 3 | 2 | The same delay, but veering is rarer because more voters vote |
| 7 | 4 | 3 | Higher chance of a tie on the first round, faster resolution later |

A dead leader is the easy case. The harder case is a leader that is alive but unreachable from one follower. That follower times out honestly, because from where it stands there is no leader. Raft accepts this: an unreachable leader means a new leader, and the old one is expected to step down. The old leader will hear a higher term from the next candidate or from a follower that joined the new term, and it steps down immediately. Clients that still have the old leader cached may see a rejected write, so a client must retry against the current leader rather than treating a cached address as authoritative.

Two candidates can even trade the lead in consecutive terms, each winning three votes while the other collects two. Progress resumes the moment one draw lands far enough ahead of the other to finish asking for votes before its rival wakes up. The key detail is that the winner's term advances only once per round: if A wins term 8 and then loses leadership to B in term 9, the log is still safe because the overlap rule forces B to carry every entry A committed. The term counter rises even when no leader results, so a follower that hears term 8 while still in term 7 adopts the larger number and steps down to follower before answering.

## Why randomization ends the tie

The tie itself is normal. A deterministic tie is fatal. If all five servers used the same fixed timeout of 150 ms, every election would start at nearly the same instant, every candidate would vote for itself, and the votes would split the same way forever. The cluster would burn terms without ever electing anyone. Raft avoids that by drawing each timeout independently from a range several round trips wide.

::::compare Compare fixed and randomized election timers
:::tab Fixed 150 ms
<p class="micro-label">What happens</p>

Every follower wakes together. In a five-server cluster, all four survivors campaign in the same term, split the four votes, and retry. The pattern repeats with the same timing, so the cluster can stay leaderless for as long as the process keeps starting from a heartbeat.

**Verdict:** liveness is lost under a deterministic tie. Safety is intact, which is exactly what makes the failure boring and dangerous.
:::
:::tab Random 150 to 300 ms
<p class="micro-label">What happens</p>

Two wake-ups tie only when their draws land within a round trip of each other. With a 150 ms range and a 2 ms network, a specific pair collides in roughly 1.3 of 100 rounds. The next round draws again, so a run of ties shrinks fast.

**Verdict:** the same protocol, with liveness restored by independence. This is the production default.
:::
:::tab Random, RTT too large
<p class="micro-label">What happens</p>

Randomization cannot help if one round trip is longer than the whole timeout range. A candidate's request arrives after the receiver has already campaigned, every time. Elections churn and no leader lasts long enough to replicate anything.

**Verdict:** the timing budget is wrong, not the election algorithm. Widen the range or shorten the path.
:::
::::

The safest way to reason about these numbers is one inequality from the Raft paper[^2]: `broadcastTime << electionTimeout << MTBF`. The broadcast time is how long one heartbeat takes. The election timeout is the random window. MTBF is the mean time between failures for one server. Each `<<` buys room for the layer to its left to be slow without the layer to its right interfering.

<figure class="breakout">
<svg class="diagram" viewBox="0 0 720 230" role="img" aria-labelledby="fig-budget">
  <title id="fig-budget">Timing budget on a logarithmic axis: broadcast time of a few milliseconds, election timeout of 150 to 300 milliseconds, and mean time between failures measured in weeks to months.</title>
  <text class="d-label-strong" x="28" y="28">Timing budget, log scale</text>
  <text class="d-label" x="28" y="46">order of magnitude, not linear width</text>
  <rect class="d-node-ok" x="28" y="66" width="74" height="24" rx="2"/>
  <text x="112" y="83">broadcastTime · about 5 ms</text>
  <rect class="d-node-warn" x="28" y="110" width="232" height="24" rx="2"/>
  <text x="270" y="127">electionTimeout · 150 to 300 ms</text>
  <rect class="d-node" x="28" y="154" width="660" height="24" rx="2"/>
  <text x="672" y="171" text-anchor="end">MTBF · weeks to months</text>
  <line class="d-accent" x1="28" y1="196" x2="688" y2="196"/>
  <text class="d-label" x="28" y="214">each gap buys tolerance: slow heartbeat, late vote, or a failed server</text>
</svg>
<figcaption>
  <span class="fig-id">FIG 2.3</span>
  <span>The three clocks that must stay ordered. A healthy cluster spends almost all of its time waiting, not electing.</span>
  <span class="scroll-note">Swipe the timeline sideways to compare the three clocks.</span>
</figcaption>
</figure>

:::callout note The one number to remember
Election timeouts are drawn per follower, per round. Randomization is not a tie-breaker added after the fact; it is what turns a deterministic deadlock into a rare, self-clearing delay.
:::

The election timer is small enough to read in one sitting. What matters is the reset rule: any valid `AppendEntries` from the current leader resets the timer, even if the follower has nothing new to append. A heartbeat that carries no entries still proves the leader exists. A candidate that receives a valid `AppendEntries` for its own term also steps down, because the sender has already won that term. A candidate that receives a `RequestVote` for a higher term adopts that term and steps down before deciding whether to grant the vote. Those three reactions are the entire interaction between the timer and the role machine, and they are why a single delayed heartbeat is usually harmless while a systematically slow one is fatal.

```go
// follower loop, simplified from the Raft paper, section 5.2
for {
    base := 150 * time.Millisecond
    timeout := base + time.Duration(rand.Intn(150))*time.Millisecond

    select {
    case <-heartbeatCh:
        continue // a live leader exists: restart the wait
    case <-time.After(timeout):
        if role == Leader {
            continue
        }
        currentTerm++
        votedFor = self
        role = Candidate
        votes := askForVotes(currentTerm)
        if votes >= quorum() {
            role = Leader
            startHeartbeats()
        }
    }
}
```

:::callout warn When the budget breaks
A cross-region cluster with a 180 ms round trip and a 150 to 300 ms election timeout will elect leaders that immediately lose them. The protocol is not slow; the timeout range is too close to the network delay. Measure the real round trip before choosing the window.
:::

A useful sanity check is to compute how many round trips fit inside the shortest draw. If the slowest voter is 20 ms away and the shortest timeout is 150 ms, one election request and its answer fit more than three times inside the window, leaving room for a queue spike. If the slowest voter is 90 ms away, the same window holds less than one round trip, and almost every attempt will collide with a rival's timer. The fix is not to lower the quorum or change the vote rule; it is to widen the election window and shorten the path between voters.

::::predict Write the decision rule you would apply, then the answer.
A wins term 7. At 14:02:19 a heartbeat is delayed by 40 ms on its way to D. D's timeout for this round is 212 ms. Does D campaign in term 8?

:::answer
No. A 40 ms delay is far below D's 212 ms timeout, so the heartbeat resets the timer at +40 ms and nothing happens. A late heartbeat only starts an election when the delay exceeds the receiver's drawn timeout, which is exactly what the timing budget prevents.

If D's timeout had been misconfigured to 31 ms, D would campaign in term 8 and A would step down on seeing the higher term. Correctness would hold; progress would stall.
:::
::::

:::quiz Which change makes a repeated split vote less likely without weakening safety?
- [x] Draw each server's election timeout at random from a range several round trips wide.
  why: Yes. Independent draws break the symmetry that produces the tie. The voting rules do not move, so safety is untouched.
- [ ] Lower the quorum from three votes to two in a five-server cluster.
  why: No. Two disjoint pairs could elect two leaders in the same term. That is the single guarantee Raft never gives up.
- [ ] Let a candidate vote twice in the same term.
  why: No. A double vote lets two candidates both reach three votes, and it corrupts the one-vote-per-term rule.
- [ ] Make heartbeats slower than the election timeout.
  why: No. Followers would start elections while the leader is healthy, so leaders would churn instead of settling.
:::

## Checks and the terminal gate

You have seen one specific tie, the role machine behind it, and the timer that breaks the symmetry. The last step is to say it back in your own numbers. The gate below belongs to the session, not to the page. Take the prompt into your terminal and answer it there.

:::checkpoint election, timing, quorum
Explain why two candidates in the same term cannot both win, then draw three timeout values that would have avoided the tie in the trace above.
:::

:::callout ok You are done when
You can state the quorum rule for five servers without counting on your fingers, and you can explain the timing inequality with numbers from your own cluster. Anything less is a reread, not a pass.
:::
