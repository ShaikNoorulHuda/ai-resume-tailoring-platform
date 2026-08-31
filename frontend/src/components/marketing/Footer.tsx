import Link from "next/link";

const LINKS = ["About", "Contact", "Privacy", "Terms", "Careers", "Help"];

export function Footer() {
  return (
    <footer className="border-t border-border/60 px-6 py-12">
      <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-5 sm:flex-row">
        <p className="text-sm text-muted-foreground">
          © {new Date().getFullYear()} AI Career Intelligence Platform
        </p>
        <nav className="flex flex-wrap justify-center gap-x-6 gap-y-2">
          {LINKS.map((label) => (
            <Link
              key={label}
              href="#"
              className="text-sm text-muted-foreground transition-colors hover:text-foreground"
            >
              {label}
            </Link>
          ))}
        </nav>
      </div>
    </footer>
  );
}
