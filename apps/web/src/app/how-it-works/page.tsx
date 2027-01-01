import type { Metadata } from "next";

import { PipelineDiagram } from "@/components/site/pipeline-diagram";
import { SiteFooter } from "@/components/site/site-footer";
import { SiteHeader } from "@/components/site/site-header";
import { draft } from "@/lib/copy";

export const metadata: Metadata = {
  title: "How it works, LitLens",
  description: "How LitLens reads your papers and answers from them, and where it can go wrong.",
};

const EVALS_URL = "https://github.com/likithjayaramgowda/Research_Tool/tree/main/evals/results";
const link = "rounded-md underline underline-offset-4";

// From evals/results/README.md (2026-12-11): 120b, top 10 passages, the baseline run.
const RESULTS = [
  { measure: "The passage with the answer is among the 10 found", got: "0.52", target: "0.85" },
  { measure: "Answer sentences fully supported by their citations", got: "0.72", target: "0.90" },
  { measure: "Unanswerable questions handled correctly", got: "0.95", target: "0.90" },
];

export default function HowItWorksPage() {
  return (
    <>
      <SiteHeader />
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-16 sm:px-8">
        <h1 className="text-3xl">{draft("How it works")}</h1>
        <p className="reading mt-4">
          {draft(
            "There are two paths through LitLens. One runs once for each paper you upload. The other runs every time you ask a question. They meet at the stored passages.",
          )}
        </p>
        <PipelineDiagram />

        <Section id="citations" title={draft("Why every sentence has a citation")}>
          <p className="reading">
            {draft(
              "A language model can write a fluent sentence that no paper says. So LitLens gives the model numbered passages, asks it to cite one for every sentence, and then checks the reply with ordinary code. A sentence that cites nothing, cites a passage that was not sent, or quotes words that passage does not contain is removed. If none are left, or more than half failed, you get no answer. Choosing a citation shows you the passage on its page, so you can check it yourself.",
            )}
          </p>
        </Section>

        <Section id="scope" title={draft("What topics and @-mentions do")}>
          <p className="reading">
            {draft(
              "A topic is its own library. A question searches only the papers of the topic you have chosen, so papers from another project cannot get into the answer.",
            )}
          </p>
          <p className="reading mt-3">
            {draft(
              "Typing @ and choosing a paper narrows a question to it: all ten passages come from that paper. With two to five papers, the ten places are split evenly between them, so a comparison sees every side. A chosen paper with nothing relevant is left out, and the answer says so.",
            )}
          </p>
        </Section>

        <Section id="cards" title={draft("What a paper card is")}>
          <p className="reading">
            {draft(
              "A card sums up one paper in five fields: its question, method, data, findings and limitations. You make it when you ask for it, one paper at a time, and it counts against a daily allowance. Each field is one or two sentences from that paper only, with a citation that opens the highlighted passage. Limitations are the ones the authors state.",
            )}
          </p>
          <p className="reading mt-3">
            {draft(
              "The same kind of check as for answers runs on every card. A sentence that cites nothing, cites a passage that was not sent, or quotes words that passage does not contain is removed. So is a sentence with a number that the passage it cites does not contain. A field the writer left empty says “Not found in the passages LitLens read.” A field the writer filled, and a check then took out, says “Left out: LitLens could not confirm it in the passages.” LitLens reads only a handful of passages from the paper, so an empty field does not prove the paper is silent. If every field is empty, no card is saved.",
            )}
          </p>
          <p className="reading mt-3">
            {draft(
              "A second AI model then reads each sentence of a card you made against only the passages it cites. It never removes anything: a sentence it doubts stays, with a grey note, “Check this one”, and its reason in a line. If that second look could not run, the card says “Not double-checked.” It is a warning from another model, not proof. The cards on the demo were each read by a person and say “Written by AI, checked by a person”.",
            )}
          </p>
        </Section>

        <Section id="relevance" title={draft("How relevant a paper is, and the gaps")}>
          <p className="reading">
            {draft(
              "Write what you are researching, then ask LitLens to check your papers against it. Each paper gets one word, Relevant, Partly or Not relevant, and a reason of one or two sentences that cite the paper's own passages. LitLens reads only a few passages from each paper, so “Not relevant” means those passages do not fit your topic. It does not say the paper has no link to it. If you change your topic, the old verdicts say “Checked against an earlier topic” until you check again.",
            )}
          </p>
          <p className="reading mt-3">
            {draft(
              "Research gaps have two parts, kept apart. The first is what the authors of each paper say is limited or left open, in their own words, with a short label from LitLens. The second is ideas LitLens suggests from at least three papers' stated gaps. Those are not the authors'. They rest only on the papers in your topic, so others may already have worked on them. Check before you rely on one. A code check removes any idea that quotes words the papers do not contain, rests on one paper only, or claims that nothing has been done.",
            )}
          </p>
        </Section>

        <Section id="limits" title={draft("The limits, honestly")}>
          <h3 className="text-lg">{draft("The search can miss the passage that answers you")}</h3>
          <p className="reading mt-2">
            {draft(
              "Only ten passages reach the model. If the one that matters is ranked eleventh, the answer is written without it: it may say it can't find something your papers do contain, or answer from a weaker passage. “I can't find this” reports what the search found. It does not prove your papers are silent.",
            )}
          </p>
          <h3 className="mt-6 text-lg">{draft("A citation is not proof")}</h3>
          <p className="reading mt-2">
            {draft(
              "The checks show that a sentence points at a passage that was really sent. They cannot show that the passage supports what the sentence says. The model can read it wrongly, or add a familiar detail the paper never states. Read the passage before you rely on the sentence.",
            )}
          </p>
          <h3 className="mt-6 text-lg">{draft("What the tests measured")}</h3>
          <p className="reading mt-2">
            {draft(
              "A set of 40 questions the demo papers answer and 20 they don't, run once on 11 December 2026:",
            )}
          </p>
          <table className="border-rule mt-4 w-full max-w-[70ch] border-collapse text-sm">
            <thead>
              <tr className="border-rule border-b text-left">
                <th scope="col" className="py-2 pr-4 font-semibold">
                  {draft("Measure")}
                </th>
                <th scope="col" className="py-2 pr-4 font-semibold">
                  {draft("Measured")}
                </th>
                <th scope="col" className="py-2 font-semibold">
                  {draft("Target")}
                </th>
              </tr>
            </thead>
            <tbody>
              {RESULTS.map((row) => (
                <tr key={row.measure} className="border-rule border-b">
                  <th scope="row" className="py-2 pr-4 text-left font-normal">
                    {draft(row.measure)}
                  </th>
                  <td className="py-2 pr-4">{row.got}</td>
                  <td className="py-2">{row.target}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="reading mt-4">
            {draft(
              "Two of the three are below target. The second is probably lower than shown, because the model used as judge accepted some sentences it should not have. These 60 questions were also used to tune settings, which flatters the numbers.",
            )}{" "}
            <a href={EVALS_URL} className={link}>
              {draft("Read the full results on GitHub")}
            </a>
            .
          </p>
        </Section>
      </main>
      <SiteFooter />
    </>
  );
}

function Section({
  id,
  title,
  children,
}: {
  id: string;
  title: string;
  children: React.ReactNode;
}) {
  return (
    <section aria-labelledby={`${id}-heading`} className="mt-12 max-w-[70ch]">
      <h2 id={`${id}-heading`} className="mb-4 text-xl">
        {title}
      </h2>
      {children}
    </section>
  );
}
