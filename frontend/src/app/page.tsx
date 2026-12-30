import { ArrowRightIcon } from "lucide-react";
import Link from "next/link";

import { Button } from "@/shared/ui/button";

const STEPS = [
  { title: "Ask", text: "One question about your business, by text, in English or Hinglish." },
  {
    title: "The board discusses",
    text: "The Strategist picks the executives your question needs. They analyse it, then discuss what each found.",
  },
  {
    title: "One verdict",
    text: "You get one answer: Viable, Viable with conditions, or Not viable, with next steps and risks.",
  },
];

const FACTS = [
  {
    title: "Numbers from code",
    text: "Margin, runway, break-even, CAC and LTV are worked out by calculators, never guessed by the model.",
  },
  { title: "Free to start", text: "The Free plan needs no payment. Paid plans add executives and stronger models." },
  {
    title: "You control your data",
    text: "Delete a business or your whole account at any time. It is removed for good after 30 days.",
  },
  {
    title: "A person when you need one",
    text: "Talk to a Disha consultant from the Personalised Call page.",
  },
];

export default function HomePage() {
  return (
    <>
      <section className="grid items-center gap-12 pb-16 lg:grid-cols-12">
        <div className="lg:col-span-6">
          <p className="eyebrow mb-6">Disha Startup Advisory</p>
          <h1 className="text-5xl sm:text-6xl">A board of advisers for your first business.</h1>
          <p className="max-w-xl text-lg text-muted-foreground">
            Ask one question. A board of AI executives discusses it. You get one answer with a
            verdict.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Button asChild size="lg">
              <Link href="/businesses">
                Start free
                <ArrowRightIcon aria-hidden="true" />
              </Link>
            </Button>
            <Button asChild size="lg" variant="outline">
              <Link href="/plans">See the plans</Link>
            </Button>
          </div>
        </div>
        <div className="lg:col-span-6">
          <BoardDrawing />
        </div>
      </section>

      <section className="-mx-4 bg-band px-4 py-14 sm:-mx-6 sm:px-6 md:-mx-10 md:px-10">
        <h2 className="mt-0">How a session works</h2>
        <ol className="grid list-none gap-8 pl-0! md:grid-cols-3">
          {STEPS.map((step, index) => (
            <li key={step.title} className="mt-0! border-t-2 border-rule pt-4">
              <span className="num block text-5xl font-light">{index + 1}</span>
              <span className="mt-4 block text-lg font-medium">{step.title}</span>
              <span className="mt-1 block text-muted-foreground">{step.text}</span>
            </li>
          ))}
        </ol>
      </section>

      <section className="pt-6">
        {FACTS.map((fact) => (
          <div key={fact.title} className="split">
            <p className="split-label text-lg">{fact.title}</p>
            <p className="text-muted-foreground">{fact.text}</p>
          </div>
        ))}
      </section>
    </>
  );
}

// The board as a line drawing: the founder's question goes to the Strategist, who picks
// executives; their work comes back as one verdict. Black lines only (currentColor), so it
// follows light and dark mode.
function BoardDrawing() {
  const executives = ["CMO", "CFO", "Funding Finder", "CCO", "CEO", "COO"];
  const width = 520;
  const step = width / executives.length;
  return (
    <figure className="m-0">
      <svg viewBox="0 0 520 380" role="img" className="h-auto w-full max-w-xl"
        aria-label="Your question goes to the Strategist, who picks executives; their work comes back as one verdict.">
        <defs>
          <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">
            <path d="M0 0 L10 5 L0 10 z" fill="currentColor" />
          </marker>
        </defs>
        <g fill="none" stroke="currentColor" strokeWidth="1.5">
          {/* question */}
          <rect x="160" y="8" width="200" height="44" />
          <line x1="260" y1="52" x2="260" y2="86" markerEnd="url(#arrow)" />
          {/* strategist */}
          <rect x="160" y="88" width="200" height="52" strokeWidth="3" />
          {/* lines to the executives */}
          <line x1="260" y1="140" x2="260" y2="164" />
          <line x1={step / 2} y1="164" x2={width - step / 2} y2="164" />
          {executives.map((_, i) => (
            <line key={i} x1={step / 2 + i * step} y1="164" x2={step / 2 + i * step} y2="190" />
          ))}
          {executives.map((_, i) => (
            <rect key={i} x={i * step + 4} y="190" width={step - 8} height="56" />
          ))}
          {/* back to one verdict */}
          {executives.map((_, i) => (
            <line key={i} x1={step / 2 + i * step} y1="246" x2={step / 2 + i * step} y2="272" />
          ))}
          <line x1={step / 2} y1="272" x2={width - step / 2} y2="272" />
          <line x1="260" y1="272" x2="260" y2="306" markerEnd="url(#arrow)" />
          <rect x="130" y="308" width="260" height="64" strokeWidth="3" />
        </g>
        <g fill="currentColor" fontFamily="inherit" textAnchor="middle">
          <text x="260" y="36" fontSize="14">Your question</text>
          <text x="260" y="120" fontSize="16" fontWeight="500">Strategist</text>
          {executives.map((name, i) =>
            name === "Funding Finder" ? (
              <text key={name} x={step / 2 + i * step} y="214" fontSize="12">
                <tspan x={step / 2 + i * step} dy="0">Funding</tspan>
                <tspan x={step / 2 + i * step} dy="15">Finder</tspan>
              </text>
            ) : (
              <text key={name} x={step / 2 + i * step} y="222" fontSize="12">{name}</text>
            ),
          )}
          <text x="260" y="336" fontSize="16" fontWeight="500">One verdict</text>
          <text x="260" y="356" fontSize="12" className="fill-muted-foreground">■ ■ □ Viable with conditions</text>
        </g>
      </svg>
    </figure>
  );
}
