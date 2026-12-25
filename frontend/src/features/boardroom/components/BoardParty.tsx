// The founder's board as a small party of pixel-art mascots, in the style of a game's party
// screen: one tile per member the plan seats, with its name and what it is doing now. While the
// board works, a member who is working bobs, a member who finished gets a tick, and a member who
// failed turns grey. The sprites are inline SVG built once in sprites.ts: no image files, so
// nothing to download or cache.

import { agentName } from "@/shared/lib/format";

import { spriteOf } from "../sprites";
import { type AgentState, agentRow, type RowLook, strategistRow } from "./BoardProgress";

type Props = {
  members: string[]; // roles the founder's plan seats, Strategist first
  step: string; // empty: nothing asked yet on this page
  agents: Record<string, AgentState>; // executives the Strategist picked, by role
  running: boolean;
};

type Look = { status: string; mark: RowLook["mark"] | "idle" | "out" };

// Steps before the Strategist has picked anyone.
const BEFORE_PICKING = new Set(["reading", "planning", "searching"]);

export function BoardParty({ members, step, agents, running }: Props) {
  return (
    <section aria-label="Your board" className="border-2 border-rule p-3">
      <p className="eyebrow mb-2">Your board</p>
      <ul className="flex list-none flex-wrap gap-2 pl-0!">
        {members.map((role) => (
          <Member key={role} role={role} look={lookOf(role, step, agents, running)} />
        ))}
      </ul>
    </section>
  );
}

function lookOf(role: string, step: string, agents: Record<string, AgentState>, running: boolean): Look {
  if (step === "") return { status: "Ready", mark: "idle" };
  if (role === "strategist") return withWord(strategistRow(step, running).mark);
  const state = agents[role];
  if (state) return withWord(agentRow(state, false, running).mark);
  if (running && BEFORE_PICKING.has(step)) return { status: "Waiting", mark: "idle" };
  return { status: "Sitting out", mark: "out" };
}

const WORDS: Record<RowLook["mark"], string> = {
  working: "Working",
  done: "Done",
  failed: "Failed",
  stopped: "Stopped",
};

function withWord(mark: RowLook["mark"]): Look {
  return { status: WORDS[mark], mark };
}

function Member({ role, look }: { role: string; look: Look }) {
  const sprite = spriteOf(role);
  const faded = look.mark === "out" || look.mark === "failed" || look.mark === "stopped";
  return (
    <li className="mt-0! w-[4.5rem] text-center"title={`${agentName(role)}: ${look.status}`}>
      <div className="relative mx-auto grid size-14 place-items-center bg-band">
        {sprite && (
          <svg viewBox="0 0 16 16" width="44" height="44" shapeRendering="crispEdges"
            role="img" aria-label={`${agentName(role)}, the ${sprite.animal}`}
            className={`${look.mark === "working" ? "sprite-bob" : ""} ${faded ? "opacity-40 grayscale" : ""}`}>
            {sprite.pixels.map((p) => (
              <rect key={`${p.x}-${p.y}`} x={p.x} y={p.y} width={p.w} height={1} fill={p.fill} />
            ))}
          </svg>
        )}
        {look.mark === "done" && (
          <span aria-hidden="true" className="absolute -top-1.5 -right-1.5 grid size-5 place-items-center bg-foreground text-xs text-background">
            ✓
          </span>
        )}
        {look.mark === "working" && (
          <span aria-hidden="true" className="working-dot absolute top-1 right-1" />
        )}
      </div>
      <p className="mt-1 text-xs leading-tight font-medium">{agentName(role)}</p>
      <p className={`mt-0! truncate text-xs ${look.mark === "failed" ? "text-signal" : "text-muted-foreground"}`}>
        {look.status}
      </p>
    </li>
  );
}
