import { draft } from "@/lib/copy";

interface Step {
  title: string;
  text: string;
}

// Each step is what the code does: worker/litlens_worker, api/app/questions.py.
const UPLOAD: Step[] = [
  { title: "Upload", text: "Your PDF goes to private storage." },
  { title: "Parse", text: "A background worker reads the pages, headings and tables." },
  { title: "Chunks", text: "The text is cut into short passages that keep their page." },
  { title: "Embeddings", text: "Each passage becomes numbers that stand for its meaning." },
];

const QUESTION: Step[] = [
  { title: "Question", text: "You ask in your own words. It is turned into numbers too." },
  {
    title: "Hybrid search",
    text: "Passages are found by meaning and by exact words. Ten are kept.",
  },
  {
    title: "Early refusal",
    text: "If none is close enough, it stops here. No language model is called.",
  },
  { title: "Answer", text: "A language model writes from those ten passages only." },
  { title: "Citation check", text: "Code removes any sentence whose citation does not check out." },
];

/** Both paths in one still picture (D19: nothing moves on a page you read). */
export function PipelineDiagram() {
  return (
    <figure aria-labelledby="diagram-caption" className="mt-10">
      <div className="grid gap-8 md:grid-cols-2">
        <Path title={draft("When you upload a paper")} steps={UPLOAD} />
        <Path title={draft("When you ask a question")} steps={QUESTION} />
      </div>
      <div className="border-ink bg-desk mt-4 rounded-lg border-2 p-4 text-center">
        <p className="font-heading font-semibold">{draft("Stored passages and embeddings")}</p>
        <p className="text-graphite mt-1 text-sm">
          {draft("The upload path writes them. Hybrid search reads them.")}
        </p>
      </div>
      <figcaption id="diagram-caption" className="text-graphite mt-3 text-xs">
        {draft("The two paths of LitLens: reading a paper, and answering a question.")}
      </figcaption>
    </figure>
  );
}

function Path({ title, steps }: { title: string; steps: Step[] }) {
  return (
    <div>
      <h2 className="mb-4 text-lg">{title}</h2>
      <ol className="flex list-none flex-col p-0">
        {steps.map((step, i) => (
          <li key={step.title} className="flex flex-col">
            {/* The line that joins one step to the next. */}
            {i > 0 && <span aria-hidden className="bg-graphite mx-auto h-5 w-px" />}
            <div className="border-graphite bg-sheet rounded-lg border p-4">
              <h3 className="text-base">{draft(step.title)}</h3>
              <p className="mt-1 text-sm">{draft(step.text)}</p>
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}
