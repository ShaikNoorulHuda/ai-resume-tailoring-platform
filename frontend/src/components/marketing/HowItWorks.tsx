const STEPS = [
  { step: "1", title: "Upload Resume", description: "Upload your master resume — PDF, DOCX, or TXT." },
  { step: "2", title: "Build Career Profile", description: "We extract a structured profile you can review and edit." },
  { step: "3", title: "Discover Matching Jobs", description: "See jobs ranked by how well they match your profile." },
  { step: "4", title: "Tailor Resume", description: "Generate a version of your resume targeted to one job description." },
  { step: "5", title: "Apply", description: "Download the ATS-ready PDF and apply on the source site." },
];

export function HowItWorks() {
  return (
    <section className="mx-auto max-w-6xl px-6 py-20">
      <h2 className="mb-10 text-center text-3xl font-semibold tracking-tight">How it works</h2>
      <div className="grid grid-cols-1 gap-8 sm:grid-cols-5">
        {STEPS.map((item) => (
          <div key={item.step} className="flex flex-col items-center text-center">
            <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-full bg-primary text-sm font-semibold text-primary-foreground">
              {item.step}
            </div>
            <h3 className="mb-1 font-medium">{item.title}</h3>
            <p className="text-sm text-muted-foreground">{item.description}</p>
          </div>
        ))}
      </div>
    </section>
  );
}
