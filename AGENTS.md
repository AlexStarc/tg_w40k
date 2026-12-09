# AGENTS.md

## xmemory — agent memory (MANDATORY for context-heavy work)

This project uses [xmemory](https://xmemory.ai) as structured agent memory. Two MCP servers are configured in `opencode.json`:

- `xmemory-c061af68` — working memory instance `c061af68-b1b3-4ded-b033-3985b35d72dd` (tasks, execution steps, tool knowledge, project facts, open questions)
- `xmemory-admin` — admin connection for creating new memory instances (dynamic schemas)

### When to WRITE

- Task starts: record goal + session context (Task)
- After each significant step: action, tool/command, result, observations (ExecutionStep)
- Learned something about a tool/command: purpose, parameters, pitfalls, lessons (ToolKnowledge)
- Discovered a durable project fact: environment, convention, decision + rationale, gotcha (ProjectFact)
- Hit a blocker or open question (OpenQuestion)

Use `write_async` by default (non-blocking). Use `write` (sync) only when you must read the data back immediately. Plain free-form text is fine — xmemory extracts structured objects via the instance schema.

### When to READ

- At the start of any non-trivial task: ask what is already known about this project/task area
- Before repeating work that a previous session may have done
- When hitting a weird failure — someone may have recorded the gotcha already

### Dynamic schema creation

When a task needs a domain-specific memory that the working-memory instance does not cover,
create a dedicated instance:

1. `admin_generate_schema` with a detailed description (what to store, what objects matter, what questions will be asked)
2. `admin_create_instance` from the generated YAML; name it `tg_w40k <purpose>`
3. Report the new instance ID to the user in your final message
4. Record the new instance in this file (see "Registered instances") so future sessions know it exists

If the user has explicitly defined a schema/instance for the task, use that instead of creating a new one.

### Never store

- Secrets, API keys, credentials, tokens
- Large file contents (store the path + a summary instead)

### Registered instances

| Instance | ID | Purpose |
|---|---|---|
| tg_w40k agent memory | `c061af68-b1b3-4ded-b033-3985b35d72dd` | Working memory: tasks, steps, tool usage, facts, blockers |

Project bindings live in `.xmemory.json` (committable, no secrets).
