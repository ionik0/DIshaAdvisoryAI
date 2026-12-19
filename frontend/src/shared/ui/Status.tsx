// Loading and error lines, the same on every page.

export function Loading() {
  return <p className="muted">Loading...</p>;
}

export function ErrorLine({ text }: { text: string }) {
  return (
    <p className="error" role="alert">
      {text}
    </p>
  );
}
