import type { ReactNode } from "react";
import { finishSetup, goToStep } from "../actions/settings";
import { Field, NotesModel, SettingsForm, SpeechFields } from "../components/Fields";
import type { SettingsPage } from "../contract";

type Step = { title: string; Fields: (props: { settings: SettingsPage }) => ReactNode };

const STEPS: Step[] = [
  {
    title: "Your name",
    Fields: ({ settings }) => (
      <>
        <Field
          name="YOUR_NAME"
          label="As people say it on calls"
          value={settings.your_name}
          settings={settings}
        />
        <p className="soft">So “Sam will do it” becomes your task. You can skip this.</p>
      </>
    ),
  },
  { title: "Who writes the notes", Fields: NotesModel },
  {
    title: "Speech",
    Fields: ({ settings }) => (
      <>
        <p className="soft">
          {settings.speech_ready
            ? "Docker is running and speech to text answers."
            : "Start Docker Desktop, then come back. You can skip this and start a call later."}
        </p>
        <SpeechFields settings={settings} />
      </>
    ),
  },
];

/** The first start: a few questions, one step at a time. */
export function SetupView({ step, settings }: { step: number; settings: SettingsPage }) {
  const { title, Fields } = STEPS[step];
  const isLast = step === STEPS.length - 1;
  const goOn = () => (isLast ? void finishSetup() : goToStep(step + 1));
  return (
    <div className="wrap">
      <h1>{title}</h1>
      <SettingsForm onEnter={goOn}>
        <Fields settings={settings} />
        <div className="go">
          <button type="button" className="btn" onClick={goOn}>
            {isLast ? "Done" : "Next"}
          </button>
        </div>
      </SettingsForm>
    </div>
  );
}
