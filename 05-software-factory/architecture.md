# A minimal agent factory: Strands harness on AgentCore Runtime

*Reference architecture. Built from the official Strands and Amazon Bedrock AgentCore documentation. Current as of 24 September 2026.*

## What Strands harness is

Strands harness is a thin composition layer over the Strands Harness SDK. The SDK holds the model loop, tools, context management, sessions, memory, and hooks. The harness assembles those pieces into one agent with tested defaults and a tuned system prompt. The factory, `create_harness()` in Python or `createHarness()` in TypeScript, works in three steps. It resolves your options into SDK objects, such as a `Model` from a `provider/name` string, a memory manager, and intervention handlers. It assembles the built-in tools, plugins, subagents, and behaviors. It then constructs a plain `Agent`, and nothing wraps that agent afterward ([Compose with the Strands Harness SDK](https://strandsagents.com/docs/user-guide/harness/composing-with-sdk/)).

<div class="figure">
<svg viewBox="0 0 912 252" xmlns="http://www.w3.org/2000/svg" role="img">
<defs><marker id="s1-g" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#8a96a8"/></marker><marker id="s1-o" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#FF9900"/></marker><marker id="s1-b" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#0052CC"/></marker><marker id="s1-r" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#de350b"/></marker><marker id="s1-gr" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#1e7e34"/></marker><marker id="s1-d" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#232F3E"/></marker></defs>
<text x="128.0" y="14.0" font-size="8.5" fill="#6b7a90" text-anchor="middle" font-weight="700">WHAT THE DEFAULTS COVER</text>
<path d="M109.7 58.8 A62 62 0 0 1 146.3 58.8 L136.3 91.3 A28 28 0 0 0 119.7 91.3 Z" fill="#0052CC" stroke="#ffffff" stroke-width="1.6"/>
<text x="128.0" y="47.5" font-size="9.5" fill="#44546f" text-anchor="middle" font-weight="normal">Tools</text>
<path d="M148.0 59.3 A62 62 0 0 1 177.6 80.9 L150.4 101.2 A28 28 0 0 0 137.0 91.5 Z" fill="#0052CC" stroke="#ffffff" stroke-width="1.6"/>
<text x="169.7" y="64.1" font-size="9.5" fill="#44546f" text-anchor="start" font-weight="normal">Context</text>
<path d="M178.7 82.3 A62 62 0 0 1 190.0 117.1 L156.0 117.6 A28 28 0 0 0 150.9 101.9 Z" fill="#0052CC" stroke="#ffffff" stroke-width="1.6"/>
<text x="195.5" y="99.6" font-size="9.5" fill="#44546f" text-anchor="start" font-weight="normal">Caching</text>
<path d="M190.0 118.9 A62 62 0 0 1 178.7 153.7 L150.9 134.1 A28 28 0 0 0 156.0 118.4 Z" fill="#0052CC" stroke="#ffffff" stroke-width="1.6"/>
<text x="195.5" y="143.4" font-size="9.5" fill="#44546f" text-anchor="start" font-weight="normal">Memory</text>
<path d="M177.6 155.1 A62 62 0 0 1 148.0 176.7 L137.0 144.5 A28 28 0 0 0 150.4 134.8 Z" fill="#9dbcf0" stroke="#ffffff" stroke-width="1.6"/>
<text x="169.7" y="178.9" font-size="9.5" fill="#44546f" text-anchor="start" font-weight="normal">Bounds</text>
<path d="M146.3 177.2 A62 62 0 0 1 109.7 177.2 L119.7 144.7 A28 28 0 0 0 136.3 144.7 Z" fill="#0052CC" stroke="#ffffff" stroke-width="1.6"/>
<text x="128.0" y="197.5" font-size="9.5" fill="#44546f" text-anchor="middle" font-weight="normal">Agents</text>
<path d="M108.0 176.7 A62 62 0 0 1 78.4 155.1 L105.6 134.8 A28 28 0 0 0 119.0 144.5 Z" fill="#0052CC" stroke="#ffffff" stroke-width="1.6"/>
<text x="86.3" y="178.9" font-size="9.5" fill="#44546f" text-anchor="end" font-weight="normal">Sandbox</text>
<path d="M77.3 153.7 A62 62 0 0 1 66.0 118.9 L100.0 118.4 A28 28 0 0 0 105.1 134.1 Z" fill="#0052CC" stroke="#ffffff" stroke-width="1.6"/>
<text x="60.5" y="143.4" font-size="9.5" fill="#44546f" text-anchor="end" font-weight="normal">Evals</text>
<path d="M66.0 117.1 A62 62 0 0 1 77.3 82.3 L105.1 101.9 A28 28 0 0 0 100.0 117.6 Z" fill="#0052CC" stroke="#ffffff" stroke-width="1.6"/>
<text x="60.5" y="99.6" font-size="9.5" fill="#44546f" text-anchor="end" font-weight="normal">Cost</text>
<path d="M78.4 80.9 A62 62 0 0 1 108.0 59.3 L119.0 91.5 A28 28 0 0 0 105.6 101.2 Z" fill="#0052CC" stroke="#ffffff" stroke-width="1.6"/>
<text x="86.3" y="64.1" font-size="9.5" fill="#44546f" text-anchor="end" font-weight="normal">Observe</text>
<circle cx="128.0" cy="118.0" r="25" fill="#0052CC"/>
<text x="128.0" y="117.0" font-size="8.5" fill="#ffffff" text-anchor="middle" font-weight="700">Core</text>
<text x="128.0" y="127.0" font-size="8.5" fill="#ffffff" text-anchor="middle" font-weight="700">loop</text>
<rect x="8.0" y="226.0" width="12.0" height="10.0" rx="2" fill="#0052CC" stroke="#0052CC" stroke-width="1"/>
<text x="24.0" y="235.0" font-size="8.5" fill="#44546f" text-anchor="start" font-weight="normal">built in</text>
<rect x="92.0" y="226.0" width="12.0" height="10.0" rx="2" fill="#9dbcf0" stroke="#9dbcf0" stroke-width="1"/>
<text x="108.0" y="235.0" font-size="8.5" fill="#44546f" text-anchor="start" font-weight="normal">partial</text>
<rect x="176.0" y="226.0" width="12.0" height="10.0" rx="2" fill="#ffffff" stroke="#8a96a8" stroke-width="1" stroke-dasharray="4 3"/>
<text x="192.0" y="235.0" font-size="8.5" fill="#44546f" text-anchor="start" font-weight="normal">yours to build</text>
<rect x="270.0" y="0.0" width="642.0" height="252.0" rx="8" fill="#f8f9fb" stroke="#dfe1e6" stroke-width="1.2"/>
<text x="286.0" y="21.0" font-size="11.5" fill="#1a1a2e" text-anchor="start" font-weight="700">create_harness() resolves, assembles, and constructs one plain Agent</text>
<rect x="286.0" y="36.0" width="120.0" height="40.0" rx="5" fill="#232F3E" stroke="#232F3E" stroke-width="1.2"/>
<text x="346.0" y="54.5" font-size="10" fill="#ffffff" text-anchor="middle" font-weight="600" font-family="SFMono-Regular, Menlo, Consolas, monospace">create_harness()</text>
<text x="346.0" y="66.0" font-size="8.5" fill="#c9d2de" text-anchor="middle" font-weight="normal">every option optional</text>
<rect x="430.0" y="36.0" width="118.0" height="40.0" rx="5" fill="#e6f0ff" stroke="#b3d4ff" stroke-width="1.2"/>
<text x="489.0" y="54.5" font-size="10" fill="#1a1a2e" text-anchor="middle" font-weight="600">1 Resolve</text>
<text x="489.0" y="66.0" font-size="8.5" fill="#44546f" text-anchor="middle" font-weight="normal">Model, memory, gates</text>
<rect x="566.0" y="36.0" width="118.0" height="40.0" rx="5" fill="#e6f0ff" stroke="#b3d4ff" stroke-width="1.2"/>
<text x="625.0" y="54.5" font-size="10" fill="#1a1a2e" text-anchor="middle" font-weight="600">2 Assemble</text>
<text x="625.0" y="66.0" font-size="8.5" fill="#44546f" text-anchor="middle" font-weight="normal">tools, plugins, subagent</text>
<rect x="702.0" y="36.0" width="96.0" height="40.0" rx="5" fill="#e6f0ff" stroke="#b3d4ff" stroke-width="1.2"/>
<text x="750.0" y="54.5" font-size="10" fill="#1a1a2e" text-anchor="middle" font-weight="600">3 Construct</text>
<text x="750.0" y="66.0" font-size="8.5" fill="#44546f" text-anchor="middle" font-weight="normal">one Agent() call</text>
<rect x="814.0" y="36.0" width="84.0" height="40.0" rx="5" fill="#FF9900" stroke="#FF9900" stroke-width="1.2"/>
<text x="856.0" y="54.5" font-size="10" fill="#232F3E" text-anchor="middle" font-weight="600">plain Agent</text>
<text x="856.0" y="66.0" font-size="8.5" fill="#4a3200" text-anchor="middle" font-weight="normal">no wrapper</text>
<line x1="408.0" y1="56.0" x2="428.0" y2="56.0" stroke="#232F3E" stroke-width="1.4" marker-end="url(#s1-d)"/>
<line x1="550.0" y1="56.0" x2="564.0" y2="56.0" stroke="#232F3E" stroke-width="1.4" marker-end="url(#s1-d)"/>
<line x1="686.0" y1="56.0" x2="700.0" y2="56.0" stroke="#232F3E" stroke-width="1.4" marker-end="url(#s1-d)"/>
<line x1="800.0" y1="56.0" x2="812.0" y2="56.0" stroke="#232F3E" stroke-width="1.4" marker-end="url(#s1-d)"/>
<path d="M346 78 V94 H856 V80" fill="none" stroke="#FF9900" stroke-width="1.4" stroke-dasharray="4 3" marker-end="url(#s1-o)"/>
<rect x="380.0" y="87.0" width="446.0" height="14.0" rx="2" fill="#f8f9fb" stroke="none" stroke-width="1.2"/>
<text x="603.0" y="97.0" font-size="8.5" fill="#9a5b00" text-anchor="middle" font-weight="600">unnamed arguments such as name= or sandbox= pass through to Agent(), and your value wins</text>
<text x="286.0" y="122.0" font-size="8" fill="#6b7a90" text-anchor="start" font-weight="700">BUILT-IN TOOLS AND PLUGINS</text>
<rect x="286.0" y="128.0" width="38.0" height="18.0" rx="9" fill="#ffffff" stroke="#dfe1e6" stroke-width="1"/>
<text x="305.0" y="140.0" font-size="8.5" fill="#44546f" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">shell</text>
<rect x="328.0" y="128.0" width="32.8" height="18.0" rx="9" fill="#ffffff" stroke="#dfe1e6" stroke-width="1"/>
<text x="344.4" y="140.0" font-size="8.5" fill="#44546f" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">read</text>
<rect x="364.8" y="128.0" width="38.0" height="18.0" rx="9" fill="#ffffff" stroke="#dfe1e6" stroke-width="1"/>
<text x="383.8" y="140.0" font-size="8.5" fill="#44546f" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">write</text>
<rect x="406.8" y="128.0" width="32.8" height="18.0" rx="9" fill="#ffffff" stroke="#dfe1e6" stroke-width="1"/>
<text x="423.2" y="140.0" font-size="8.5" fill="#44546f" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">edit</text>
<rect x="443.6" y="128.0" width="58.8" height="18.0" rx="9" fill="#ffffff" stroke="#dfe1e6" stroke-width="1"/>
<text x="473.0" y="140.0" font-size="8.5" fill="#44546f" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">web_fetch</text>
<rect x="506.4" y="128.0" width="64.0" height="18.0" rx="9" fill="#ffffff" stroke="#dfe1e6" stroke-width="1"/>
<text x="538.4" y="140.0" font-size="8.5" fill="#44546f" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">web_search</text>
<rect x="574.4" y="128.0" width="136.8" height="18.0" rx="9" fill="#ffffff" stroke="#dfe1e6" stroke-width="1"/>
<text x="642.8" y="140.0" font-size="8.5" fill="#44546f" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">programmatic_tool_caller</text>
<rect x="715.2" y="128.0" width="53.6" height="18.0" rx="9" fill="#ffffff" stroke="#dfe1e6" stroke-width="1"/>
<text x="742.0" y="140.0" font-size="8.5" fill="#44546f" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">subagent</text>
<rect x="780.8" y="128.0" width="38.0" height="18.0" rx="9" fill="#fffae6" stroke="#f5c56b" stroke-width="1"/>
<text x="799.8" y="140.0" font-size="8.5" fill="#1a1a2e" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">todos</text>
<rect x="822.8" y="128.0" width="69.2" height="18.0" rx="9" fill="#fffae6" stroke="#f5c56b" stroke-width="1"/>
<text x="857.4" y="140.0" font-size="8.5" fill="#1a1a2e" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">environment</text>
<text x="286.0" y="162.0" font-size="8" fill="#6b7a90" text-anchor="start" font-weight="700">DEFAULTS ON, EACH ONE OVERRIDABLE</text>
<rect x="286.0" y="168.0" width="84.8" height="18.0" rx="9" fill="#e6f0ff" stroke="#b3d4ff" stroke-width="1"/>
<text x="328.4" y="180.0" font-size="8.5" fill="#1a1a2e" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">caching=&quot;auto&quot;</text>
<rect x="376.8" y="168.0" width="126.4" height="18.0" rx="9" fill="#e6f0ff" stroke="#b3d4ff" stroke-width="1"/>
<text x="440.0" y="180.0" font-size="8.5" fill="#1a1a2e" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">context_manager=&quot;auto&quot;</text>
<rect x="509.2" y="168.0" width="100.4" height="18.0" rx="9" fill="#e6f0ff" stroke="#b3d4ff" stroke-width="1"/>
<text x="559.4" y="180.0" font-size="8.5" fill="#1a1a2e" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">./.agent/sessions</text>
<rect x="615.6" y="168.0" width="90.0" height="18.0" rx="9" fill="#e6f0ff" stroke="#b3d4ff" stroke-width="1"/>
<text x="660.6" y="180.0" font-size="8.5" fill="#1a1a2e" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">./.agent/memory</text>
<rect x="711.6" y="168.0" width="90.0" height="18.0" rx="9" fill="#e6f0ff" stroke="#b3d4ff" stroke-width="1"/>
<text x="756.6" y="180.0" font-size="8.5" fill="#1a1a2e" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">./.agent/skills</text>
<rect x="286.0" y="198.0" width="612.0" height="44.0" rx="6" fill="#34465c" stroke="none" stroke-width="1.2"/>
<text x="298.0" y="214.0" font-size="10" fill="#ffffff" text-anchor="start" font-weight="700">Strands Harness SDK underneath</text>
<rect x="298.0" y="219.0" width="59.0" height="17.0" rx="9" fill="#3d5068" stroke="#51657f" stroke-width="1"/>
<text x="327.5" y="230.5" font-size="8.5" fill="#e0e6ed" text-anchor="middle" font-weight="normal">model loop</text>
<rect x="362.0" y="219.0" width="35.5" height="17.0" rx="9" fill="#3d5068" stroke="#51657f" stroke-width="1"/>
<text x="379.8" y="230.5" font-size="8.5" fill="#e0e6ed" text-anchor="middle" font-weight="normal">tools</text>
<rect x="402.5" y="219.0" width="44.9" height="17.0" rx="9" fill="#3d5068" stroke="#51657f" stroke-width="1"/>
<text x="424.9" y="230.5" font-size="8.5" fill="#e0e6ed" text-anchor="middle" font-weight="normal">context</text>
<rect x="452.4" y="219.0" width="49.6" height="17.0" rx="9" fill="#3d5068" stroke="#51657f" stroke-width="1"/>
<text x="477.2" y="230.5" font-size="8.5" fill="#e0e6ed" text-anchor="middle" font-weight="normal">sessions</text>
<rect x="507.0" y="219.0" width="40.2" height="17.0" rx="9" fill="#3d5068" stroke="#51657f" stroke-width="1"/>
<text x="527.1" y="230.5" font-size="8.5" fill="#e0e6ed" text-anchor="middle" font-weight="normal">memory</text>
<rect x="552.2" y="219.0" width="35.5" height="17.0" rx="9" fill="#3d5068" stroke="#51657f" stroke-width="1"/>
<text x="570.0" y="230.5" font-size="8.5" fill="#e0e6ed" text-anchor="middle" font-weight="normal">hooks</text>
<rect x="592.7" y="219.0" width="73.1" height="17.0" rx="9" fill="#3d5068" stroke="#51657f" stroke-width="1"/>
<text x="629.2" y="230.5" font-size="8.5" fill="#e0e6ed" text-anchor="middle" font-weight="normal">interventions</text>
<rect x="670.8" y="219.0" width="44.9" height="17.0" rx="9" fill="#3d5068" stroke="#51657f" stroke-width="1"/>
<text x="693.3" y="230.5" font-size="8.5" fill="#e0e6ed" text-anchor="middle" font-weight="normal">sandbox</text>
<rect x="720.7" y="219.0" width="35.5" height="17.0" rx="9" fill="#3d5068" stroke="#51657f" stroke-width="1"/>
<text x="738.5" y="230.5" font-size="8.5" fill="#e0e6ed" text-anchor="middle" font-weight="normal">Graph</text>
<rect x="761.2" y="219.0" width="35.5" height="17.0" rx="9" fill="#3d5068" stroke="#51657f" stroke-width="1"/>
<text x="779.0" y="230.5" font-size="8.5" fill="#e0e6ed" text-anchor="middle" font-weight="normal">Swarm</text>
</svg>
</div>

Every factory option is optional ([configuration reference](https://strandsagents.com/docs/user-guide/harness/reference/configuration/)). The default model is `bedrock/global.anthropic.claude-opus-4-8` with reasoning on. Prompt caching and context management are on, and sessions, long-term memory, and Agent Skills live under `./.agent/`. [AWS reports](https://strandsagents.com/blog/introducing-strands-harness/) that the context defaults drove most of a 28% lower token cost than other harnesses on the same models.

## The seams you build on

Three seams let you change the agent and keep the harness. First, any argument that the factory does not name passes straight to the `Agent` constructor, and your explicit value wins over the default. That is how `name`, `sandbox`, or `system_prompt` reach the agent. Second, the returned agent is yours to change after construction, including `agent.system_prompt` and the tools. Third, the harness exports what it composes: `HARNESS_CONTRACT`, `build_system_prompt`, and in Python `resolve_memory` and `resolve_interventions`. An agent built from raw SDK blocks can still use the tuned prompt through `build_system_prompt`.

Use the raw SDK when the agent has a shape that the harness does not assume. Examples are a tool set with no shell, a custom agent loop, and an orchestration of many agents. Because the harness returns a plain `Agent`, you move only that part to the SDK and keep the rest.

## What the factory is

The factory is two libraries and one seam. `create_harness()` from the `strands-harness` package returns a plain Strands `Agent`. That agent already has a shell, file tools, web access, long-term memory, and context management configured. Every argument to the factory is optional ([configuration reference](https://strandsagents.com/docs/user-guide/harness/reference/configuration/)). `BedrockAgentCoreApp` from the `bedrock-agentcore` package turns a plain Python function into the HTTP service that Amazon Bedrock AgentCore Runtime expects. The seam between them is about ten lines of code. That is the whole of what you write to move a local agent into a hosted one.

AgentCore Runtime is a serverless host for agents. It gives each session a dedicated microVM, which is a small virtual machine with its own CPU, memory, and filesystem. The microVM is terminated when the session ends ([deploy to AgentCore Runtime](https://strandsagents.com/docs/user-guide/sdk/deploy/deploy_to_bedrock_agentcore/)). That microVM is the reason the deployed agent needs no sandbox of its own. A harness agent running on your laptop needs a Docker container to keep its shell away from your files. A harness agent on AgentCore Runtime is already inside one.

The container contract is short. Build for ARM64, listen on port 8080, answer `POST /invocations`, and answer `GET /ping` for health checks. `BedrockAgentCoreApp` gives you the server and both endpoints, and the deploy command builds for ARM64, so the contract costs you nothing to meet.

## How this chapter runs

The figure shows the factory as this chapter builds it. `cli.py` on your laptop starts one stage at a time with a SigV4-signed call, then polls until that stage ends. `agent.py` on AgentCore Runtime runs each stage as its own harness agent in one microVM, so all stages share one workspace. The reviewer sends the work back to the builder until it approves, three rounds at most. Nothing is released until a person answers yes. Every stage sends metrics, traces, and log lines to CloudWatch.

<div class="figure">
<svg viewBox="0 0 912 612" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="The software factory from goal to release">
<defs><marker id="f0-o" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#FF9900"/></marker><marker id="f0-b" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#0052CC"/></marker><marker id="f0-r" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#de350b"/></marker><marker id="f0-d" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#232F3E"/></marker><marker id="f0-g" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#8a96a8"/></marker></defs>
<text x="0" y="13" font-size="8.5" fill="#6b7a90" text-anchor="start" font-weight="700">THE SOFTWARE FACTORY: ONE GOAL IN, ONE REVIEWED RELEASE OUT</text>
<rect x="0" y="40" width="170" height="196" rx="5" fill="#232F3E" stroke="#232F3E" stroke-width="1.2"/>
<text x="85" y="62" font-size="10" fill="#ffffff" text-anchor="middle" font-weight="600">your laptop</text>
<text x="85" y="75" font-size="8.5" fill="#c9d2de" text-anchor="middle" font-weight="normal">cli.py or test.py</text>
<rect x="7.0" y="88" width="156" height="18" rx="9" fill="#3d5068" stroke="#51657f" stroke-width="1"/>
<text x="85" y="100" font-size="8" fill="#e0e6ed" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">uv run cli.py &quot;goal&quot;</text>
<rect x="7.0" y="110" width="156" height="18" rx="9" fill="#3d5068" stroke="#51657f" stroke-width="1"/>
<text x="85" y="122" font-size="8" fill="#e0e6ed" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">boto3 signs SigV4</text>
<rect x="7.0" y="132" width="156" height="18" rx="9" fill="#3d5068" stroke="#51657f" stroke-width="1"/>
<text x="85" y="144" font-size="8" fill="#e0e6ed" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">start a stage, then poll</text>
<rect x="7.0" y="154" width="156" height="18" rx="9" fill="#3d5068" stroke="#51657f" stroke-width="1"/>
<text x="85" y="166" font-size="8" fill="#e0e6ed" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">prints STAGE and DONE</text>
<rect x="7.0" y="176" width="156" height="18" rx="9" fill="#3d5068" stroke="#51657f" stroke-width="1"/>
<text x="85" y="188" font-size="8" fill="#e0e6ed" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">retries Bedrock errors 3x</text>
<rect x="7.0" y="198" width="156" height="18" rx="9" fill="#3d5068" stroke="#51657f" stroke-width="1"/>
<text x="85" y="210" font-size="8" fill="#e0e6ed" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">holds the round loop</text>
<line x1="172" y1="83" x2="212" y2="83" stroke="#FF9900" stroke-width="1.4" marker-end="url(#f0-o)"/>
<text x="192" y="77" font-size="8" fill="#9a5b00" text-anchor="middle" font-weight="600">SigV4</text>
<rect x="214" y="24" width="698" height="364" rx="8" fill="#f8f9fb" stroke="#dfe1e6" stroke-width="1.2"/>
<text x="230" y="42" font-size="8.5" fill="#6b7a90" text-anchor="start" font-weight="700">AMAZON BEDROCK AGENTCORE RUNTIME  ·  ONE microVM PER WORK ITEM</text>
<text x="230" y="56" font-size="8.5" fill="#44546f" text-anchor="start" font-weight="normal">every call carries runtimeSessionId = sdlc-&lt;uuid&gt;, so every stage lands in the same microVM</text>
<rect x="230" y="64" width="664" height="36" rx="5" fill="#232F3E" stroke="#232F3E" stroke-width="1.2"/>
<text x="562" y="79" font-size="10" fill="#ffffff" text-anchor="middle" font-weight="600">agent.py  ·  @app.entrypoint</text>
<text x="562" y="93" font-size="8.5" fill="#c9d2de" text-anchor="middle" font-weight="normal">stage: start that agent as a background task   ·   status: return new progress   ·   read: return one file</text>
<rect x="230.0" y="140" width="100" height="50" rx="5" fill="#232F3E" stroke="#232F3E" stroke-width="1.2"/>
<text x="280.0" y="162" font-size="10" fill="#ffffff" text-anchor="middle" font-weight="600">1 · Plan</text>
<text x="280.0" y="175" font-size="8.5" fill="#c9d2de" text-anchor="middle" font-weight="normal">planner agent</text>
<rect x="230.0" y="198" width="100" height="18" rx="9" fill="#e6f0ff" stroke="#b3d4ff" stroke-width="1"/>
<text x="280.0" y="210" font-size="8" fill="#1a1a2e" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">read, write, web</text>
<rect x="230.0" y="220" width="100" height="18" rx="9" fill="#e3fcef" stroke="#abf5d1" stroke-width="1"/>
<text x="280.0" y="232" font-size="8" fill="#1a1a2e" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">requirements, spec</text>
<line x1="331.0" y1="165" x2="341.8" y2="165" stroke="#232F3E" stroke-width="1.4" marker-end="url(#f0-d)"/>
<rect x="342.8" y="140" width="100" height="50" rx="5" fill="#232F3E" stroke="#232F3E" stroke-width="1.2"/>
<text x="392.8" y="162" font-size="10" fill="#ffffff" text-anchor="middle" font-weight="600">2 · Build</text>
<text x="392.8" y="175" font-size="8.5" fill="#c9d2de" text-anchor="middle" font-weight="normal">builder agent</text>
<rect x="342.8" y="198" width="100" height="18" rx="9" fill="#e6f0ff" stroke="#b3d4ff" stroke-width="1"/>
<text x="392.8" y="210" font-size="8" fill="#1a1a2e" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">all tools, memory</text>
<rect x="342.8" y="220" width="100" height="18" rx="9" fill="#e3fcef" stroke="#abf5d1" stroke-width="1"/>
<text x="392.8" y="232" font-size="8" fill="#1a1a2e" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">code, README</text>
<line x1="443.8" y1="165" x2="454.6" y2="165" stroke="#232F3E" stroke-width="1.4" marker-end="url(#f0-d)"/>
<rect x="455.6" y="140" width="100" height="50" rx="5" fill="#232F3E" stroke="#232F3E" stroke-width="1.2"/>
<text x="505.6" y="162" font-size="10" fill="#ffffff" text-anchor="middle" font-weight="600">3 · Test</text>
<text x="505.6" y="175" font-size="8.5" fill="#c9d2de" text-anchor="middle" font-weight="normal">tester agent</text>
<rect x="455.6" y="198" width="100" height="18" rx="9" fill="#e6f0ff" stroke="#b3d4ff" stroke-width="1"/>
<text x="505.6" y="210" font-size="8" fill="#1a1a2e" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">all tools</text>
<rect x="455.6" y="220" width="100" height="18" rx="9" fill="#e3fcef" stroke="#abf5d1" stroke-width="1"/>
<text x="505.6" y="232" font-size="8" fill="#1a1a2e" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">tests, test report</text>
<line x1="556.6" y1="165" x2="567.4" y2="165" stroke="#232F3E" stroke-width="1.4" marker-end="url(#f0-d)"/>
<rect x="568.4" y="140" width="100" height="50" rx="5" fill="#232F3E" stroke="#232F3E" stroke-width="1.2"/>
<text x="618.4" y="162" font-size="10" fill="#ffffff" text-anchor="middle" font-weight="600">4 · Review</text>
<text x="618.4" y="175" font-size="8.5" fill="#c9d2de" text-anchor="middle" font-weight="normal">reviewer agent</text>
<rect x="568.4" y="198" width="100" height="18" rx="9" fill="#e6f0ff" stroke="#b3d4ff" stroke-width="1"/>
<text x="618.4" y="210" font-size="8" fill="#1a1a2e" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">read, shell only</text>
<rect x="568.4" y="220" width="100" height="18" rx="9" fill="#e3fcef" stroke="#abf5d1" stroke-width="1"/>
<text x="618.4" y="232" font-size="8" fill="#1a1a2e" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">review, verdict</text>
<line x1="669.4" y1="165" x2="680.2" y2="165" stroke="#232F3E" stroke-width="1.4" marker-end="url(#f0-d)"/>
<rect x="681.2" y="140" width="100" height="50" rx="5" fill="#fffae6" stroke="#f5c56b" stroke-width="1.2"/>
<text x="731.2" y="162" font-size="10" fill="#1a1a2e" text-anchor="middle" font-weight="600">5 · You approve</text>
<text x="731.2" y="175" font-size="8" fill="#44546f" text-anchor="middle" font-weight="normal">yes or no in cli.py</text>
<rect x="681.2" y="198" width="100" height="18" rx="9" fill="#fffae6" stroke="#f5c56b" stroke-width="1"/>
<text x="731.2" y="210" font-size="8" fill="#1a1a2e" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">APPROVED first</text>
<rect x="681.2" y="220" width="100" height="18" rx="9" fill="#fffae6" stroke="#f5c56b" stroke-width="1"/>
<text x="731.2" y="232" font-size="8" fill="#1a1a2e" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">nothing ships early</text>
<line x1="782.2" y1="165" x2="793.0" y2="165" stroke="#232F3E" stroke-width="1.4" marker-end="url(#f0-d)"/>
<rect x="794.0" y="140" width="100" height="50" rx="5" fill="#232F3E" stroke="#232F3E" stroke-width="1.2"/>
<text x="844.0" y="162" font-size="10" fill="#ffffff" text-anchor="middle" font-weight="600">6 · Release</text>
<text x="844.0" y="175" font-size="8.5" fill="#c9d2de" text-anchor="middle" font-weight="normal">release agent</text>
<rect x="794.0" y="198" width="100" height="18" rx="9" fill="#e6f0ff" stroke="#b3d4ff" stroke-width="1"/>
<text x="844.0" y="210" font-size="8" fill="#1a1a2e" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">read, write, shell</text>
<rect x="794.0" y="220" width="100" height="18" rx="9" fill="#e3fcef" stroke="#abf5d1" stroke-width="1"/>
<text x="844.0" y="232" font-size="8" fill="#1a1a2e" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">release.md</text>
<path d="M618.4 139 C618.4 112 392.8 112 392.8 139" fill="none" stroke="#de350b" stroke-width="1.6" stroke-dasharray="4 3" marker-end="url(#f0-r)"/>
<rect x="401.6" y="111" width="208" height="12" rx="0" fill="#f8f9fb" stroke="#f8f9fb" stroke-width="0"/>
<text x="505.6" y="120" font-size="8.5" fill="#de350b" text-anchor="middle" font-weight="700">REVISION NEEDED · AT MOST 3 ROUNDS</text>
<text x="280.0" y="132" font-size="8" fill="#6b7a90" text-anchor="middle" font-weight="normal">your goal</text>
<rect x="230" y="250" width="664" height="18" rx="9" fill="#fffae6" stroke="#f5c56b" stroke-width="1"/>
<text x="562" y="262" font-size="8.5" fill="#1a1a2e" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">/tmp/factory/&lt;work item&gt;   one workspace, read and written by every stage in turn</text>
<rect x="230" y="280" width="664" height="96" rx="8" fill="#232F3E" stroke="#232F3E" stroke-width="0"/>
<text x="246" y="298" font-size="8.5" fill="#FF9900" text-anchor="start" font-weight="700">GUARDS THAT KEEP A STAGE FROM HANGING</text>
<text x="246" y="316" font-size="9.5" fill="#ffffff" text-anchor="start" font-weight="normal">A stage never runs a command that does not return. It starts a test server in the background with a timeout.</text>
<text x="246" y="332" font-size="9.5" fill="#ffffff" text-anchor="start" font-weight="normal">A stage that sends nothing for 10 minutes fails with a reason. No stage runs longer than 80 minutes.</text>
<text x="246" y="348" font-size="9.5" fill="#ffffff" text-anchor="start" font-weight="normal">An MCP server whose command the runtime does not have is skipped, so it cannot fail every stage.</text>
<text x="246" y="364" font-size="9.5" fill="#ffffff" text-anchor="start" font-weight="normal">Every tool call is logged and streamed, so a quiet stage still shows what it is running.</text>
<text x="214" y="476" font-size="8.5" fill="#6b7a90" text-anchor="start" font-weight="700">THE RUNTIME SIGNS EACH OF THESE CALLS WITH SigV4, AS ITS EXECUTION ROLE</text>
<rect x="214" y="412" width="222" height="48" rx="5" fill="#e6f0ff" stroke="#b3d4ff" stroke-width="1.2"/>
<text x="325" y="432" font-size="10" fill="#1a1a2e" text-anchor="middle" font-weight="600">Amazon Bedrock</text>
<text x="325" y="446" font-size="8.5" fill="#44546f" text-anchor="middle" font-weight="normal">Claude Sonnet 5 runs every agent</text>
<rect x="452" y="412" width="222" height="48" rx="5" fill="#e6f0ff" stroke="#b3d4ff" stroke-width="1.2"/>
<text x="563" y="432" font-size="10" fill="#1a1a2e" text-anchor="middle" font-weight="600">AWS MCP Server</text>
<text x="563" y="446" font-size="8.5" fill="#44546f" text-anchor="middle" font-weight="normal">AWS documentation and AWS APIs</text>
<rect x="690" y="412" width="222" height="48" rx="5" fill="#FF9900" stroke="#FF9900" stroke-width="1.2"/>
<text x="801" y="432" font-size="10" fill="#1a1a2e" text-anchor="middle" font-weight="600">Amazon CloudWatch</text>
<text x="801" y="446" font-size="8.5" fill="#44546f" text-anchor="middle" font-weight="normal">metrics, X-Ray traces, logs</text>
<line x1="325" y1="390" x2="325" y2="410" stroke="#0052CC" stroke-width="1.4" marker-end="url(#f0-b)"/>
<line x1="563" y1="390" x2="563" y2="410" stroke="#0052CC" stroke-width="1.4" marker-end="url(#f0-b)"/>
<line x1="801" y1="390" x2="801" y2="410" stroke="#FF9900" stroke-width="1.4" marker-end="url(#f0-o)"/>
<path d="M85 238 L85 492 L801 492 L801 462" fill="none" stroke="#FF9900" stroke-width="1.2" stroke-dasharray="4 3" marker-end="url(#f0-o)"/>
<rect x="96" y="486" width="262" height="12" rx="0" fill="#ffffff" stroke="#ffffff" stroke-width="0"/>
<text x="100" y="495" font-size="8" fill="#9a5b00" text-anchor="start" font-weight="normal">cli.py sends its own spans and the human-gate decisions too</text>
<rect x="0" y="504" width="912" height="108" rx="8" fill="#232F3E" stroke="#232F3E" stroke-width="0"/>
<text x="16" y="524" font-size="8.5" fill="#FF9900" text-anchor="start" font-weight="700">AGENTIC SDLC AUDIT TRAIL · OPENTELEMETRY · ON BY DEFAULT</text>
<rect x="16" y="534" width="124.0" height="18" rx="9" fill="#3d5068" stroke="#51657f" stroke-width="1"/>
<text x="78.0" y="546" font-size="8" fill="#e0e6ed" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">factory.stage.duration</text>
<rect x="148.0" y="534" width="114.0" height="18" rx="9" fill="#3d5068" stroke="#51657f" stroke-width="1"/>
<text x="205.0" y="546" font-size="8" fill="#e0e6ed" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">factory.stage.tokens</text>
<rect x="270.0" y="534" width="114.0" height="18" rx="9" fill="#3d5068" stroke="#51657f" stroke-width="1"/>
<text x="327.0" y="546" font-size="8" fill="#e0e6ed" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">factory.stage.cycles</text>
<rect x="392.0" y="534" width="104.0" height="18" rx="9" fill="#3d5068" stroke="#51657f" stroke-width="1"/>
<text x="444.0" y="546" font-size="8" fill="#e0e6ed" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">factory.stage.runs</text>
<rect x="504.0" y="534" width="129.0" height="18" rx="9" fill="#3d5068" stroke="#51657f" stroke-width="1"/>
<text x="568.5" y="546" font-size="8" fill="#e0e6ed" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">factory.review.verdicts</text>
<rect x="641.0" y="534" width="84.0" height="18" rx="9" fill="#3d5068" stroke="#51657f" stroke-width="1"/>
<text x="683.0" y="546" font-size="8" fill="#e0e6ed" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">factory.rounds</text>
<rect x="733.0" y="534" width="139.0" height="18" rx="9" fill="#3d5068" stroke="#51657f" stroke-width="1"/>
<text x="802.5" y="546" font-size="8" fill="#e0e6ed" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">factory.release.decisions</text>
<text x="16" y="572" font-size="9.5" fill="#ffffff" text-anchor="start" font-weight="normal">Metrics go to CloudWatch through its OTLP endpoint, and you query them in Query Studio. Spans factory.run, call.&lt;stage&gt;</text>
<text x="16" y="588" font-size="9.5" fill="#ffffff" text-anchor="start" font-weight="normal">and stage.&lt;stage&gt; go to X-Ray. Each stage start, tool call, and stage end is a line in the runtime log group.</text>
<text x="16" y="604" font-size="9.5" fill="#c9d2de" text-anchor="start" font-weight="normal">Every call is signed with SigV4. Nothing issues a token, and no identity provider takes part.</text>
</svg>
</div>

## SigV4 is the whole authentication story

AgentCore Runtime accepts either IAM SigV4, the AWS request signing scheme, or a JWT bearer token from an identity provider. One runtime uses one method at a time, and you create separate versions if you need both. AWS recommends SigV4 for service-to-service calls inside AWS. It recommends the JWT path when end users authenticate directly through an identity provider ([security best practices for AgentCore Runtime](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-security-best-practices.html)).

For a pipeline that you drive yourself, SigV4 is both the correct choice and the smaller one. Boto3 signs `invoke_agent_runtime` from the standard AWS credential chain, so `aws sso login` on your laptop is the entire client setup. There is no user pool to create, no token issuer to register, and no client secret to store. The same credential chain also covers the model, because the harness calls Amazon Bedrock with SigV4 as well ([harness quickstart](https://strandsagents.com/docs/user-guide/harness/quickstart/)).

Two identities take part in every invocation, and confusing them is the usual mistake.

| Identity | Signs | Needs permission for |
| --- | --- | --- |
| Your own credentials, from the local CLI | The call into the runtime | `bedrock-agentcore:InvokeAgentRuntime` on the runtime and on the endpoint |
| The runtime execution role, inside the microVM | Every AWS call the agent itself makes | `bedrock:InvokeModel`, the secret that holds the git token, CloudWatch Logs |

AWS authorizes the invoke against both the agent runtime and the agent endpoint. A request is denied if either one fails, so the caller policy must name both ARNs ([resource-based policies](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/resource-based-policies.html)).

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "InvokeTheFactory",
      "Effect": "Allow",
      "Action": "bedrock-agentcore:InvokeAgentRuntime",
      "Resource": [
        "arn:aws:bedrock-agentcore:us-west-2:111122223333:runtime/sdlc-*",
        "arn:aws:bedrock-agentcore:us-west-2:111122223333:runtime/sdlc-*/endpoint/*"
      ]
    },
    {
      "Sid": "NoUserIdDelegation",
      "Effect": "Deny",
      "Action": "bedrock-agentcore:InvokeAgentRuntimeForUser",
      "Resource": "*"
    }
  ]
}
```

The deny statement matters. `InvokeAgentRuntimeForUser` lets the caller assert a user identity as an opaque string. No identity provider inspects that string, so deny the action on every runtime that does not need it.

One property of the execution role decides how you scope it. Any code inside the microVM can read the execution role credentials from the instance metadata endpoint, which means the agent's own shell can read them. The microVM separates one session from another. It does not separate the agent from the role the agent runs as. Grant the role only what that stage of the pipeline needs. Keep the principals who can invoke the runtime at least as privileged as the role itself.

## One runtime, one session, one shared workspace

The stages of a software delivery pipeline pass files to each other. The planner writes a specification, the implementer edits a checkout, and the reviewer reads the difference between them. So the first design question is where those files live, because the microVM disappears at the end of the session.

Session storage answers it, and it is in preview today. Add one file system configuration to the runtime, and AgentCore mounts per-session storage at a path you choose. The storage is isolated per session, survives a stop and resume, needs no VPC, and needs no extra IAM permission ([file system configurations](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-filesystem-configurations.html)). Because the storage follows the session, three invocations that reuse one `runtimeSessionId` see one `/mnt/workspace`. The session id must be 33 characters or longer, so a UUID with a prefix works.

That gives the minimal shape: one container image, one runtime, one session per work item, and the stage named in the request payload. The alternative is one runtime per stage, which buys a separate execution role for each. It costs you the shared workspace, because session storage does not cross runtimes. A file system shared across runtimes means Amazon EFS or Amazon S3 Files, and both of those require a VPC. Start with one runtime and let the harness narrow each stage through its tool list. Split into separate runtimes when a stage needs AWS permissions that you refuse to give the others.

<div class="figure">
<svg viewBox="0 0 912 330" xmlns="http://www.w3.org/2000/svg" role="img">
<defs><marker id="f2-g" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#8a96a8"/></marker><marker id="f2-o" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#FF9900"/></marker><marker id="f2-b" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#0052CC"/></marker><marker id="f2-r" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#de350b"/></marker><marker id="f2-gr" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#1e7e34"/></marker><marker id="f2-d" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#232F3E"/></marker></defs>
<polygon points="0.0,22 126.3,22 136.3,36.0 126.3,50 0.0,50" fill="#FF9900"/>
<text x="68.15" y="39.6" font-size="10" fill="#232F3E" text-anchor="middle" font-weight="700">Plan</text>
<polygon points="129.3,22 255.60000000000002,22 265.6,36.0 255.60000000000002,50 129.3,50 139.3,36.0" fill="#FF9900"/>
<text x="197.45000000000002" y="39.6" font-size="10" fill="#232F3E" text-anchor="middle" font-weight="700">Specify</text>
<polygon points="258.6,22 384.90000000000003,22 394.90000000000003,36.0 384.90000000000003,50 258.6,50 268.6,36.0" fill="#FF9900"/>
<text x="326.75" y="39.6" font-size="10" fill="#232F3E" text-anchor="middle" font-weight="700">Implement</text>
<polygon points="387.90000000000003,22 514.2,22 524.2,36.0 514.2,50 387.90000000000003,50 397.90000000000003,36.0" fill="#FF9900"/>
<text x="456.05" y="39.6" font-size="10" fill="#232F3E" text-anchor="middle" font-weight="700">Test</text>
<polygon points="517.2,22 643.5,22 653.5,36.0 643.5,50 517.2,50 527.2,36.0" fill="#FF9900"/>
<text x="585.35" y="39.6" font-size="10" fill="#232F3E" text-anchor="middle" font-weight="700">Review</text>
<polygon points="646.5,22 772.8,22 782.8,36.0 772.8,50 646.5,50 656.5,36.0" fill="#FF9900"/>
<text x="714.65" y="39.6" font-size="10" fill="#232F3E" text-anchor="middle" font-weight="700">Deploy</text>
<polygon points="775.8000000000001,22 902.1,22 912.1,36.0 902.1,50 775.8000000000001,50 785.8000000000001,36.0" fill="#FF9900"/>
<text x="843.95" y="39.6" font-size="10" fill="#232F3E" text-anchor="middle" font-weight="700">Operate</text>
<path d="M843.95 21 C843.95 4 68.15 4 68.15 21" fill="none" stroke="#8a96a8" stroke-width="1.2" stroke-dasharray="4 3" marker-end="url(#f2-g)"/>
<rect x="336" y="3" width="240" height="12" fill="#ffffff"/>
<text x="456" y="12" font-size="9" fill="#6b7a90" text-anchor="middle" font-weight="normal">production feedback returns to planning</text>
<rect x="0" y="78" width="180" height="166" rx="5" fill="#232F3E" stroke="#232F3E" stroke-width="1.2"/>
<text x="90" y="100" font-size="10" fill="#ffffff" text-anchor="middle" font-weight="600">pipeline.py</text>
<text x="90" y="113" font-size="8.5" fill="#c9d2de" text-anchor="middle" font-weight="normal">runs on your laptop</text>
<rect x="39.8" y="124" width="100.4" height="18" rx="9.0" fill="#3d5068" stroke="#51657f" stroke-width="1"/><text x="90" y="136.0" font-size="8.5" fill="#e0e6ed" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">boto3 signs SigV4</text>
<rect x="47.6" y="146" width="84.8" height="18" rx="9.0" fill="#3d5068" stroke="#51657f" stroke-width="1"/><text x="90" y="158.0" font-size="8.5" fill="#e0e6ed" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">one session id</text>
<rect x="24.2" y="168" width="131.6" height="18" rx="9.0" fill="#3d5068" stroke="#51657f" stroke-width="1"/><text x="90" y="180.0" font-size="8.5" fill="#e0e6ed" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">for attempt in range(3)</text>
<rect x="204" y="78" width="708" height="166" rx="8" fill="#f8f9fb" stroke="#dfe1e6" stroke-width="1.2"/>
<text x="220" y="94" font-size="8" fill="#6b7a90" text-anchor="start" font-weight="700">ONE RUNTIME, ONE runtimeSessionId</text>
<rect x="220" y="118" width="198" height="44" rx="5" fill="#232F3E" stroke="#232F3E" stroke-width="1.2"/><text x="319.0" y="137.0" font-size="10" fill="#ffffff" text-anchor="middle" font-weight="600">planner</text><text x="319.0" y="149.0" font-size="8.5" fill="#c9d2de" text-anchor="middle" font-weight="normal">writes spec.md</text>
<rect x="271.4" y="170" width="95.2" height="18" rx="9.0" fill="#e6f0ff" stroke="#b3d4ff" stroke-width="1"/><text x="319.0" y="182.0" font-size="8.5" fill="#1a1a2e" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">read, write, web</text>
<rect x="292.2" y="192" width="53.6" height="18" rx="9.0" fill="#e6f0ff" stroke="#b3d4ff" stroke-width="1"/><text x="319.0" y="204.0" font-size="8.5" fill="#1a1a2e" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">no shell</text>
<rect x="458" y="118" width="198" height="44" rx="5" fill="#232F3E" stroke="#232F3E" stroke-width="1.2"/><text x="557.0" y="137.0" font-size="10" fill="#ffffff" text-anchor="middle" font-weight="600">implementer</text><text x="557.0" y="149.0" font-size="8.5" fill="#c9d2de" text-anchor="middle" font-weight="normal">edits the repo</text>
<rect x="517.2" y="170" width="79.6" height="18" rx="9.0" fill="#e6f0ff" stroke="#b3d4ff" stroke-width="1"/><text x="557.0" y="182.0" font-size="8.5" fill="#1a1a2e" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">all built-ins</text>
<rect x="501.6" y="192" width="110.8" height="18" rx="9.0" fill="#e6f0ff" stroke="#b3d4ff" stroke-width="1"/><text x="557.0" y="204.0" font-size="8.5" fill="#1a1a2e" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">own harness session</text>
<rect x="696" y="118" width="198" height="44" rx="5" fill="#232F3E" stroke="#232F3E" stroke-width="1.2"/><text x="795.0" y="137.0" font-size="10" fill="#ffffff" text-anchor="middle" font-weight="600">reviewer</text><text x="795.0" y="149.0" font-size="8.5" fill="#c9d2de" text-anchor="middle" font-weight="normal">grades the diff</text>
<rect x="739.6" y="170" width="110.8" height="18" rx="9.0" fill="#e6f0ff" stroke="#b3d4ff" stroke-width="1"/><text x="795.0" y="182.0" font-size="8.5" fill="#1a1a2e" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">read and shell only</text>
<rect x="763.0" y="192" width="64.0" height="18" rx="9.0" fill="#e6f0ff" stroke="#b3d4ff" stroke-width="1"/><text x="795.0" y="204.0" font-size="8.5" fill="#1a1a2e" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">memory off</text>
<line x1="421" y1="140.0" x2="455" y2="140.0" stroke="#232F3E" stroke-width="1.4" marker-end="url(#f2-d)"/>
<line x1="659" y1="140.0" x2="693" y2="140.0" stroke="#232F3E" stroke-width="1.4" marker-end="url(#f2-d)"/>
<line x1="182" y1="140.0" x2="200" y2="140.0" stroke="#FF9900" stroke-width="1.4" marker-end="url(#f2-o)"/>
<path d="M795.0 117 C795.0 96 557.0 96 557.0 117" fill="none" stroke="#de350b" stroke-width="1.6" stroke-dasharray="4 3" marker-end="url(#f2-r)"/>
<text x="676.0" y="94" font-size="8.5" fill="#de350b" text-anchor="middle" font-weight="700">REVISION NEEDED</text>
<rect x="220" y="220" width="676" height="16" rx="8" fill="#fffae6" stroke="#f5c56b" stroke-width="1"/>
<text x="558" y="231.5" font-size="8.5" fill="#1a1a2e" text-anchor="middle" font-weight="normal" font-family="SFMono-Regular, Menlo, Consolas, monospace">/mnt/workspace  shared by all three stages, because the session id is shared</text>
<rect x="0" y="258" width="912" height="68" rx="8" fill="#232F3E" stroke="#232F3E" stroke-width="0"/>
<text x="16" y="278" font-size="8.5" fill="#FF9900" text-anchor="start" font-weight="700">NO GRAPH ENGINE</text>
<text x="16" y="296" font-size="10" fill="#ffffff" text-anchor="start" font-weight="normal">Each stage is one network call, so the loop is a for statement in the driver. The runtime keeps the</text>
<text x="16" y="312" font-size="10" fill="#ffffff" text-anchor="start" font-weight="normal">files between calls. The pull request, not a prompt, is where a person approves the change.</text>
</svg>
</div>

## The pipeline in three files

The first file defines the stages. Each one is a `create_harness()` call that narrows the defaults to its job. The planner gets no shell, because a planner that can run commands will write code. The implementer does the clone, and the reviewer inherits the checkout through the shared workspace. The reviewer gets `read` and `shell` but no `write` or `edit`. It can run the tests and read the diff, and it cannot repair what it is grading. The implementer keeps every built-in tool. It also gets a harness session keyed to the work item, so a second attempt after a review remembers the first.

```python
# agents.py
import os
from strands_harness import create_harness

WORKSPACE = os.environ.get("WORKSPACE", "/mnt/workspace")
WEB = ["web_fetch", "web_search"]

def planner(work_item):
    return create_harness(
        name="planner", memory=False, builtin_tools=["read", "write"] + WEB,
        instructions=f"Turn the issue in the task into {WORKSPACE}/spec.md, with "
                     f"acceptance tests. Write no code and clone nothing.")

def implementer(work_item):
    return create_harness(
        name="implementer",
        session={"id": work_item, "dir": f"{WORKSPACE}/.agent/sessions"},
        instructions=f"Clone the repo into {WORKSPACE}/repo if it is not there yet. "
                     f"Implement {WORKSPACE}/spec.md one task at a time and run the tests. "
                     f"Read {WORKSPACE}/review.md first if it exists.")

def reviewer(work_item):
    return create_harness(
        name="reviewer", memory=False, builtin_tools=["read", "shell"],
        instructions=f"Grade the diff in {WORKSPACE}/repo against {WORKSPACE}/spec.md. "
                     f"Write your reasons to {WORKSPACE}/review.md. Reply with the single "
                     f"word APPROVED, or with REVISION NEEDED.")

STAGES = {"plan": planner, "implement": implementer, "review": reviewer}
```

The default session directory is `./.agent/sessions`, which is inside the container image rather than inside the mount, so the implementer points it at `/mnt/workspace`. Anything the agent must keep between calls belongs under the mount path.

The second file is the seam. It reads the stage name from the payload, builds that agent, and runs it. Validate the payload before you use it, because a string default does not reject a caller who sends a list of content blocks.

```python
# app.py
from bedrock_agentcore.runtime import BedrockAgentCoreApp
from agents import STAGES

app = BedrockAgentCoreApp()

@app.entrypoint
def invoke(payload):
    stage, task = payload.get("stage"), payload.get("task")
    if stage not in STAGES or not isinstance(task, str) or not task.strip():
        return {"error": "payload needs a known stage and a non-empty string task"}
    agent = STAGES[stage](payload["work_item"])
    return {"stage": stage, "text": str(agent(task))}

if __name__ == "__main__":
    app.run()
```

The third file is the pipeline, and it runs on your laptop. It holds the only loop in the design.

```python
# pipeline.py
import json, sys, uuid, boto3

RUNTIME_ARN, ISSUE = sys.argv[1], open("issue.md").read()
client = boto3.client("bedrock-agentcore")
work_item = f"sdlc-{uuid.uuid4()}"          # 33 characters or longer

def call(stage, task):
    response = client.invoke_agent_runtime(
        agentRuntimeArn=RUNTIME_ARN, runtimeSessionId=work_item, qualifier="DEFAULT",
        payload=json.dumps({"stage": stage, "work_item": work_item, "task": task}).encode())
    return json.loads(response["response"].read())["text"]

call("plan", f"Write the specification for this issue.\n\n{ISSUE}")
for attempt in range(1, 4):
    call("implement", "Implement the specification and address any review notes.")
    if "REVISION NEEDED" not in call("review", "Grade the diff.").upper():
        print(f"approved on attempt {attempt}")
        break
else:
    sys.exit("three attempts produced no approval, read review.md in the session")
```

## Why the loop is a for statement

The Strands SDK ships `GraphBuilder`, and a local pipeline is a good fit for it, because a graph runs each node after its dependencies and passes each node's output to the nodes that depend on it. That fit disappears here. Every node is now a signed network call, and the nodes share their state through a mounted filesystem rather than through the graph. A graph engine adds a second place where control flow lives and buys nothing that `for attempt in range(1, 4)` does not already give you. The bound on the review loop is the range. The bound on any single stage is the runtime timeout.

You can still put a whole graph inside one runtime and invoke it once. That trades away per-stage retry, per-stage logs, and the option of a different execution role later, in exchange for one network call instead of three. Take that trade when the stages are short and always run together.

## Where a person approves the change

The harness gates risky tool calls through `interventions`, which pauses the agent and asks for approval. In a headless runtime there is nobody on the other side of that question. The gate never resolves, and the invocation waits until it times out. The approval boundary has to move somewhere a person actually is.

Put it on the pull request. Give the execution role read access to a secret that holds a git token, and let that token push a branch but not merge one. Then set a branch protection rule that requires a human review. The reviewer stage then grades the work and the driver bounds the attempts, while the merge stays a human act. This is a stronger boundary than a prompt, because it does not depend on the agent respecting anything.

## Deploy it and invoke it

The AgentCore CLI builds the ARM64 image, pushes it to Amazon ECR, and creates the runtime. It replaces the older `bedrock-agentcore-starter-toolkit`, so uninstall that first if you have it.

```bash
pip install strands-harness bedrock-agentcore
npm install -g @aws/agentcore
agentcore deploy
```

Test the seam before you deploy anything, because the failure modes of your payload handling are much cheaper to find locally. `python app.py` serves the same two endpoints on port 8080. The `WORKSPACE` variable moves the mount path to a directory that exists on your machine.

```bash
WORKSPACE=./work python app.py
curl -X POST http://localhost:8080/invocations -H 'Content-Type: application/json' \
  -d '{"stage": "review", "work_item": "local-test", "task": "Grade the diff."}'
```

The CLI does not configure the mount. Create the runtime through boto3 when you want session storage, or add the same `filesystemConfigurations` key to an `update_agent_runtime` call afterwards.

```python
import boto3
boto3.client("bedrock-agentcore-control").create_agent_runtime(
    agentRuntimeName="sdlc-factory",
    agentRuntimeArtifact={"containerConfiguration": {
        "containerUri": "111122223333.dkr.ecr.us-west-2.amazonaws.com/sdlc-factory:latest"}},
    networkConfiguration={"networkMode": "PUBLIC"},
    filesystemConfigurations=[{"sessionStorage": {"mountPath": "/mnt/workspace"}}],
    roleArn="arn:aws:iam::111122223333:role/SdlcFactoryExecutionRole")
```

Then run the pipeline against the ARN the call returns.

```bash
python pipeline.py arn:aws:bedrock-agentcore:us-west-2:111122223333:runtime/sdlc-factory-a1b2c3
```

## Gate changes to the agents

The pipeline checks each change to the code. Strands Evals checks changes to the agents themselves, such as a new instruction block, a narrower tool list, or a model upgrade. The `strands-evals` command installs with `strands-agents-evals`. In continuous integration, `validate` fails on schema errors before any model call, and `run` fails the build through a `--fail-on` rule ([Evals CLI](https://strandsagents.com/docs/user-guide/evals-sdk/cli/)). Add every production failure to the suite as a new case, so that the suite grows out of real defects rather than imagined ones.

```bash
strands-evals validate experiments/sdlc.json
strands-evals run experiments/sdlc.json --agent agents:implementer \
  --fail-on threshold:0.85 -o sdlc-report.json
```
