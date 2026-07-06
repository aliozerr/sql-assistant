import { ShieldCheck } from "lucide-react";

export function AccessNotice({ message }: { message: string }) {
  return (
    <article className="access-notice">
      <ShieldCheck size={18} />
      <p>{message}</p>
    </article>
  );
}
