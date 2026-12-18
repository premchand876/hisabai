import { Link } from "react-router-dom";

export default function Logo({ dark = false }: { dark?: boolean }) {
  return (
    <Link to="/" className="flex items-center gap-2 font-extrabold tracking-tight">
      <span className="grid h-9 w-9 place-items-center rounded-xl bg-primary text-accent text-lg">ح</span>
      <span className={dark ? "text-white" : "text-primary"}>Hisab<span className="text-secondary">AI</span></span>
    </Link>
  );
}
