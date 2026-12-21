import { PaymentResult } from "@/features/billing";
import { ConsentGate } from "@/features/consent";

type Props = { params: Promise<{ id: string }> };

export default async function PaidPage({ params }: Props) {
  const { id } = await params;
  return (
    <>
      <h1>Payment</h1>
      <ConsentGate>
        <PaymentResult orderId={id} />
      </ConsentGate>
    </>
  );
}
