import Link from "next/link";

export default function HomePage() {
  return (
    <>
      <h1>Disha AI boardroom</h1>
      <p>
        A minimal frontend for trying the backend on this computer. Ask your board of AI
        executives one question at a time and get one answer with a verdict.
      </p>
      <ol>
        <li>
          <Link href="/plans">Plans</Link>: what each plan gives.
        </li>
        <li>
          <Link href="/businesses">Businesses</Link>: accept the consent screen, create a
          business, start a session and ask the board.
        </li>
        <li>
          <Link href="/usage">My usage</Link>: sessions and quick tasks used and left.
        </li>
      </ol>
      <p className="muted">
        Everyone is on the Free plan until billing is built. Businesses, sessions and usage need the
        local test database; the Plans page works without it.
      </p>
    </>
  );
}
