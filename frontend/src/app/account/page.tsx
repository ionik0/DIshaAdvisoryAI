import { DeleteAccount } from "@/features/privacy";

// No consent gate: a founder who never accepted the terms can still delete their account.
export default function AccountPage() {
  return (
    <>
      <p className="eyebrow mb-4">Settings</p>
      <h1>Account</h1>
      <DeleteAccount />
    </>
  );
}
