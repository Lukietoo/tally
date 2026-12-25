export default function Home() {
  return (
    <main className="mx-auto w-full max-w-xl px-6 py-16">
      <h1 className="text-2xl font-semibold">Tally</h1>
      <p className="mt-4 leading-7">
        A bill splitter where everyone at the table taps what they ordered. It isn&apos;t built yet.
      </p>
      <p className="mt-4 leading-7">
        The finished project in this repo is{" "}
        <a className="underline" href="https://github.com/Lukietoo/tally/tree/main/event-finance">
          event finance
        </a>
        , which checks travel receipts for a hackathon.
      </p>
    </main>
  );
}
