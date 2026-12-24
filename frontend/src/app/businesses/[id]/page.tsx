import { BusinessHeader } from "@/features/businesses";
import { ConsentGate } from "@/features/consent";
import { FactList } from "@/features/memory";
import { DeleteBusiness } from "@/features/privacy";
import { QuickQuestion } from "@/features/quick_questions";
import { SessionList } from "@/features/sessions";
import { DocumentList } from "@/features/uploads";

type Props = { params: Promise<{ id: string }> };

export default async function BusinessPage({ params }: Props) {
  const { id } = await params;
  return (
    <ConsentGate>
      <BusinessHeader businessId={id} />
      <QuickQuestion businessId={id} />
      <SessionList businessId={id} />
      <FactList businessId={id} />
      <DocumentList businessId={id} />
      <DeleteBusiness businessId={id} />
    </ConsentGate>
  );
}
