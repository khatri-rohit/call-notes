import { Choice, Field, NotesModel, SettingsForm, SpeechFields } from "../components/Fields";
import type { SettingsPage } from "../contract";

const KEEP_AUDIO = { yes: "Yes, so notes can be redone", no: "No, delete it after notes" };

export const SettingsView = ({ settings }: { settings: SettingsPage }) => (
  <div className="wrap">
    <h1>Settings</h1>
    <SettingsForm>
      <h2>You</h2>
      <Field
        name="YOUR_NAME"
        label="Your name"
        value={settings.your_name}
        settings={settings}
      />
      <Field
        name="SUMMARY_LANGUAGE"
        label="Language of the notes"
        value={settings.summary_language}
        settings={settings}
      />
      <Field
        name="VOCABULARY"
        label="Words that are often misheard, separated by commas"
        value={settings.vocabulary}
        settings={settings}
      />
      <h2>Notes</h2>
      <NotesModel settings={settings} />
      <h2>Speech</h2>
      <SpeechFields settings={settings} />
      <p className="soft">
        {settings.speech_ready
          ? "Docker is running."
          : "Start Docker Desktop for speech to text."}
      </p>
      <h2>Recordings</h2>
      <Choice
        name="KEEP_AUDIO"
        label="Keep the audio"
        value={settings.keep_audio}
        options={KEEP_AUDIO}
        settings={settings}
      />
      <Field
        name="DATA_DIR"
        label="Where files are"
        value={settings.data_dir}
        settings={settings}
      />
      <p className="soft">
        Another folder is used from the next call. Files that exist are not moved.
      </p>
      {settings.in_call && <p className="soft">A change applies to the next call.</p>}
    </SettingsForm>
  </div>
);
