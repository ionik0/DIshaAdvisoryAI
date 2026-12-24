import { FounderPage } from "@/features/founders";

type Props = { params: Promise<{ id: string }> };

export default async function FounderDetailPage({ params }: Props) {
  const { id } = await params;
  return <FounderPage userId={id} />;
}
