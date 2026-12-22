import Link from "next/link";

const STEPS = [
  { href: "/plans", title: "Plans", text: "What each plan gives." },
  {
    href: "/businesses",
    title: "Businesses",
    text: "Accept the consent screen, create a business, start a session and ask the board.",
  },
  { href: "/usage", title: "My usage", text: "Sessions and quick tasks used and left." },
];

export default function HomePage() {
  return (
    <>
      <section className="grid grid-cols-12 gap-8 pb-16">
        <div className="col-span-12 lg:col-span-8">
          <p className="eyebrow mb-6">Development frontend</p>
          <h1 className="text-4xl sm:text-5xl md:text-6xl">Disha AI boardroom</h1>
          <p className="max-w-2xl text-lg text-muted-foreground">
            A minimal frontend for trying the backend on this computer. Ask your board of AI
            executives one question at a time and get one answer with a verdict.
          </p>
        </div>
      </section>

      <ol className="grid list-none grid-cols-1 gap-8 border-t pt-12 pl-0! md:grid-cols-3">
        {STEPS.map((step, index) => (
          <li key={step.href} className="mt-0!">
            <Link
              href={step.href}
              data-slot="step-link"
              className="swiss-card group block h-full no-underline"
            >
              <span className="eyebrow">{String(index + 1).padStart(2, "0")}</span>
              <span className="mt-3 block text-2xl font-light tracking-[-0.01em] group-hover:underline group-hover:decoration-tan group-hover:underline-offset-4">
                {step.title}
              </span>
              <span className="mt-2 block text-sm text-muted-foreground">{step.text}</span>
            </Link>
          </li>
        ))}
      </ol>

      <p className="mt-16 bg-band px-6 py-5 text-sm text-muted-foreground">
        Everyone is on the Free plan until billing is built. Businesses, sessions and usage need the
        local test database; the Plans page works without it.
      </p>
    </>
  );
}
