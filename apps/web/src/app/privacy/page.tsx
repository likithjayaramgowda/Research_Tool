import type { Metadata } from "next";

import { SiteFooter } from "@/components/site/site-footer";
import { SiteHeader } from "@/components/site/site-header";
import { draft } from "@/lib/copy";
import { ISSUES_URL, supportEmail } from "@/lib/site";

export const metadata: Metadata = {
  title: "Privacy policy, LitLens",
  description: "What LitLens collects, who it is shared with, and how long it is kept.",
};

// Every sentence is draft(): Likith reviews this page before it is relied on. Each statement is
// checked against docs/requirements-and-decisions.md (the decision or requirement is named).
const SECTIONS: { id: string; heading: string; paragraphs: string[] }[] = [
  {
    id: "google",
    heading: "Signing in with Google",
    paragraphs: [
      // D6
      "If you sign in with Google, LitLens receives your name and email address and nothing else from your Google account. It does not ask for access to anything else in it.",
    ],
  },
  {
    id: "papers",
    heading: "Your papers",
    paragraphs: [
      // R3, D9, D25
      "Papers you upload are private to your account: other users cannot read them. They are deleted after 30 days without activity, along with your saved questions and answers; your account stays. Signing in and opening your library counts as activity.",
    ],
  },
  {
    id: "demo",
    heading: "The demo",
    paragraphs: [
      // D8, D21, D23
      "You can try the demo without an account. A demo session is anonymous: LitLens does not ask who you are. The answers you get in a demo session are not stored; they stay in your browser while you use it. LitLens keeps only the days a session was used and a count of the questions it asked, so that the daily limit works. A demo session that has not been used for 7 days is deleted, with those counts.",
    ],
  },
  {
    id: "questions",
    heading: "Questions and answers",
    paragraphs: [
      // D5
      "When you ask a question, the question and the passages from your papers that best match it are sent to Groq, whose language models write the answer. Groq handles them under its own terms and privacy policy.",
      // D23, D9
      "In your own library, a question and its answer are saved with the topic you asked in. Server logs record that a request happened and how it went, not your question and not the text of your papers.",
      "If you make a paper card, passages from that one paper are sent to Groq in the same way, and then, to a second model there, each sentence of the card with the passages it cites, for a second look. The card is saved with the paper, in your library only. Demo sessions cannot make cards. A card is deleted with its paper.",
      "If you check your papers against your topic, the topic text you wrote and up to four papers' passages at a time are sent to Groq. If you look for research gaps, passages from one paper, or the gaps already found across your topic, are sent in the same way. What you wrote about your topic, each verdict and reason, the gaps and the ideas are saved in your library only, and deleted with the paper or the topic. Demo sessions cannot do any of this.",
    ],
  },
  {
    id: "bots",
    heading: "Checking that you are a person",
    paragraphs: [
      // D8
      "To keep automated traffic out, starting a demo session uses Cloudflare Turnstile, which checks that a visitor is a person. Cloudflare handles that check under its own privacy policy.",
    ],
  },
  {
    id: "storage",
    heading: "Cookies and browser storage",
    paragraphs: [
      "LitLens uses a cookie to keep you signed in, including in a demo session. It also remembers your light or dark theme and your citation style in your browser's storage. LitLens itself sets no advertising or tracking cookies.",
    ],
  },
  {
    id: "where",
    heading: "Where your data is kept",
    paragraphs: [
      "Accounts, papers, saved questions and usage counts are stored with Supabase. The site is hosted on Vercel.",
      // ADR 0015, ADR 0017
      "Uploaded PDFs are read and split into passages on Modal. If a paper carries an arXiv ID, that ID is sent to arXiv to look up its authors and year.",
    ],
  },
  {
    id: "download",
    heading: "Downloading your data",
    paragraphs: [
      // 4.4
      "If you are signed in, the account menu has Download my data. It gives you a JSON file with your topics, the titles of your papers, the cards you made, what you wrote about your topic, your relevance verdicts, the research gaps and ideas, and your saved questions and answers, with the paper and pages each sentence cites. It does not include the PDFs.",
    ],
  },
  {
    id: "deletion",
    heading: "Deleting your account",
    paragraphs: [
      // 4.4, D22
      "If you are signed in, the account menu has Delete my account. You need to have signed in within the last 15 minutes, or it asks you to sign in again. It then asks you to type the words, removes every topic, paper, paper card, relevance verdict, research gap, stored file, passage, saved question and answer and usage count, and finally the account itself. It usually finishes within a minute, and otherwise within about 30 minutes. It takes longer if LitLens's monthly processing allowance is spent: the deletion then waits until the allowance renews. It cannot be undone.",
      "Totals that do not say who, such as how many papers the whole site processed in a month, are kept. Logs kept by the services named above are not removed by this; they expire on those services' own schedules.",
    ],
  },
];

/** The privacy policy. A plain reading page: no new components, no banner. */
export default function PrivacyPage() {
  const email = supportEmail(process.env.NEXT_PUBLIC_SUPPORT_EMAIL);
  const link = "rounded-md underline underline-offset-4";
  return (
    <>
      <SiteHeader />
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-16 sm:px-8">
        <article className="max-w-[70ch]">
          <h1 className="text-3xl">Privacy policy</h1>
          <p className="reading text-graphite mt-3">{draft("Last updated 12 December 2026.")}</p>
          <p className="reading mt-6">
            {draft(
              "LitLens is a portfolio prototype built by Likith Jayaram Gowda. This page says what it collects and where that goes.",
            )}
          </p>
          {SECTIONS.map((section) => (
            <section key={section.id} aria-labelledby={`${section.id}-heading`} className="mt-10">
              <h2 id={`${section.id}-heading`} className="text-xl">
                {draft(section.heading)}
              </h2>
              {section.paragraphs.map((text) => (
                <p key={text} className="reading mt-3">
                  {draft(text)}
                </p>
              ))}
            </section>
          ))}
          <section aria-labelledby="contact-heading" className="mt-10">
            <h2 id="contact-heading" className="text-xl">
              {draft("Contact")}
            </h2>
            <p className="reading mt-3" data-testid="privacy-contact">
              {draft("For questions about this policy,")}{" "}
              {email ? (
                <>
                  {draft("write to")}{" "}
                  <a href={`mailto:${email}`} className={link}>
                    {email}
                  </a>{" "}
                  {draft("or")}{" "}
                </>
              ) : null}
              <a href={ISSUES_URL} className={link}>
                {draft(email ? "open an issue on GitHub" : "open an issue on the project's GitHub")}
              </a>
              .
            </p>
          </section>
        </article>
      </main>
      <SiteFooter />
    </>
  );
}
