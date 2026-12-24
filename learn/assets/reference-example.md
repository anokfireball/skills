---
title: "Raft reference manual"
description: "One-page indexed Raft reference: invariants, timing budget, RPC map, failure modes, and canonical glossary."
updated_after: "Updated after chapter 02"
source_summary: "Ongaro & Ousterhout, USENIX ATC 2014"
footer_source: "Source: Diego Ongaro and John Ousterhout, *In Search of an Understandable Consensus Algorithm*, USENIX ATC 2014. Ranges are the paper's worked values, not deployment defaults."
math: false
scripts: []
---

## Mental model

Raft turns a set of servers into one replicated state machine by electing a leader, ordering client requests into a log, and copying that log to a majority before applying it. Every decision reduces to two questions: who may lead in this term, and which current-term entry has reached a majority (committing itself and every earlier entry).

<svg class="diagram" viewBox="0 0 720 240" role="img" aria-labelledby="ref-fig-model">
  <title id="ref-fig-model">One leader receives client writes and sends AppendEntries to four followers. Once a majority stores an entry from the leader's current term, the leader advances its commit index.</title>
  <defs>
    <marker id="arrow-ref" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0 0 10 5 0 10z" fill="context-stroke"/>
    </marker>
  </defs>
  <rect class="d-node-ok" x="265" y="24" width="190" height="48" rx="2"/>
  <text x="360" y="53" text-anchor="middle">Leader · term 7</text>
  <rect class="d-node" x="40" y="150" width="120" height="44" rx="2"/>
  <text x="100" y="177" text-anchor="middle">Follower A</text>
  <rect class="d-node" x="188" y="150" width="120" height="44" rx="2"/>
  <text x="248" y="177" text-anchor="middle">Follower B</text>
  <rect class="d-node" x="412" y="150" width="120" height="44" rx="2"/>
  <text x="472" y="177" text-anchor="middle">Follower D</text>
  <rect class="d-node-fault" x="560" y="150" width="120" height="44" rx="2"/>
  <text x="620" y="177" text-anchor="middle">Follower C</text>
  <line class="d-flow" x1="330" y1="72" x2="120" y2="150" marker-end="url(#arrow-ref)"/>
  <line class="d-flow" x1="346" y1="72" x2="252" y2="150" marker-end="url(#arrow-ref)"/>
  <line class="d-flow" x1="374" y1="72" x2="460" y2="150" marker-end="url(#arrow-ref)"/>
  <line class="d-accent" x1="390" y1="72" x2="600" y2="150" stroke-dasharray="4 4"/>
  <text class="d-label" x="130" y="104">AppendEntries</text>
  <text class="d-label" x="40" y="222">majority = 3 of 5</text>
  <text class="d-label" x="206" y="222">commit on 3 logs (current term)</text>
  <text class="d-label" x="620" y="222" text-anchor="middle">C: no reply</text>
</svg>

<p class="scroll-note">Swipe the diagram sideways to see every server.</p>

## Core invariants

These five properties are the whole safety contract. Every implementation detail serves one of them.

:::invariant Election safety
At most one leader is elected per term. Two candidates in one term would need to share a voter, and each voter grants at most one vote per term.
:::

:::invariant Leader append-only
A leader never overwrites or deletes entries in its own log. It appends new entries and repairs followers by sending them its own history.
:::

:::invariant Log matching
If two logs hold an entry at the same index with the same term, then both logs are identical in every entry up to that index. The `prevLogIndex` and `prevLogTerm` check is the enforcement point.
:::

:::invariant Leader completeness
If an entry is committed in some term, every leader of a later term holds that entry. A candidate must have a log at least as up to date as every voter, so it cannot win without it.
:::

:::invariant State machine safety
If a server has applied an entry at index `i`, no other server will ever apply a different entry at `i`. Applied entries are final, and the commit index only moves forward.
:::

## Timing budget

Three clocks must stay ordered. The middle one is randomized per follower per round, which is what prevents a deterministic split vote.

| Parameter | Paper range | Rule it protects |
|---|---|---|
| `broadcastTime` | 0.5 to 20 ms | Average time to send one heartbeat and receive an answer |
| `electionTimeout` | 150 to 300 ms | Random window drawn by each follower; must dwarf one round trip |
| MTBF | weeks to months | Mean time between failures for one server; must dwarf many election windows |

<p class="mono">broadcastTime &lt;&lt; electionTimeout &lt;&lt; MTBF</p>

Read the inequality as tolerance, not as a performance target. Each gap absorbs one class of delay before it can cause an election, or an election before it can disturb the cluster.

:::callout warn Wrong-budget symptom
Repeated elections with a stable process list mean the election timeout is too close to the round trip between voters. Randomization cannot rescue a window narrower than the path.
:::

## RPC map

| RPC | Request | Response |
|---|---|---|
| `RequestVote` | `term, candidateId, lastLogIndex, lastLogTerm` | `term, voteGranted` |
| `AppendEntries` | `term, leaderId, prevLogIndex, prevLogTerm, entries, leaderCommit` | `term, success, matchIndex` |
| `InstallSnapshot` | `term, leaderId, lastIncludedIndex, lastIncludedTerm, data` | `term` |

Every RPC carries a term. A receiver that sees a smaller term acts on nothing and answers with its own term. A receiver that sees a larger term adopts it and steps down before doing anything else.

Vote rules, in order: reject an older term, reject a candidate with a less up-to-date log, grant once per term, otherwise grant. Log comparison uses the last entry term first, then the last index.

## Failure modes

| Symptom | Likely cause | First check |
|---|---|---|
| Terms advance with no leader | Split vote repeating every round | Are election windows independent and several round trips wide? |
| Leader changes every few seconds | Heartbeat slower than a follower's timeout | Compare heartbeat interval with the minimum draw and the slowest path |
| Two leaders in different terms | Expected after a partition; the old leader is stale | Clients must write to the current term, never to a cached leader |
| Commit index stalls | No majority match, or no current-term entry replicated yet (§5.4.2) | Count reachable voters, check `matchIndex`, and confirm a current-term entry (or leader no-op) is appended |
| Follower never catches up | Leader is discarding its own entries | A leader must be append-only; a repair that truncates the leader is a bug |

Membership changes need their own rule: one server at a time, with joint consensus or an equivalent overlap, so two configurations cannot elect separate leaders.

<!-- Glossary is rendered automatically from topic.json (sorted, with jump drawer). Add a manual ## Glossary section only to override it. -->
