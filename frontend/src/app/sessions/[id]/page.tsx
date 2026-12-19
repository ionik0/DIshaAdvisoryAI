import { SessionRoom } from "@/features/boardroom";
import { ConsentGate } from "@/features/consent";

type Props = { params: Promise<{ id: string }> };

export default async function SessionPage({ params }: Props) {
  const { id } = await params;
  return (
    <ConsentGate>
      <SessionRoom chatId={id} />
    </ConsentGate>
  );
}
