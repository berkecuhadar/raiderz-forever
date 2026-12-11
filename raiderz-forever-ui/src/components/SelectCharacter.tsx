import React, { useState } from 'react';
import { useI18n } from '../i18n/I18nContext';
import { LanguageSwitcher } from './LanguageSwitcher';
import { Logo } from './Logo';

export interface CharacterSelection {
  region: string;
  firstName: string;
  lastName: string;
}

interface SelectCharacterProps {
  loading: boolean;
  error: string | null;
  onSubmitSelection: (selection: CharacterSelection) => void;
}

export const SelectCharacter: React.FC<SelectCharacterProps> = ({
  loading,
  error,
  onSubmitSelection,
}) => {
  const { t } = useI18n();
  const [region, setRegion] = useState('eu');
  const [firstName, setFirstName] = useState('');
  const [lastName, setLastName] = useState('');

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!firstName.trim() || !lastName.trim()) return;
    onSubmitSelection({ region, firstName: firstName.trim(), lastName: lastName.trim() });
  };

  return (
    <main className="select-page">
      <div className="select-box">
        <div className="select-top">
          <span className="brand">
            <Logo size={28} />
            <span className="tag">{t.brand.tag}</span>
          </span>
          <LanguageSwitcher />
        </div>

        <h1>{t.selectCharacter.heading}</h1>
        <p className="desc">{t.selectCharacter.description}</p>

        <form onSubmit={handleSubmit} className="select-form">
          <label>
            {t.selectCharacter.regionLabel}
            <select value={region} onChange={(e) => setRegion(e.target.value)} disabled={loading}>
              <option value="eu">EU (Europe)</option>
              <option value="us">US (Americas)</option>
              <option value="kr">KR (Korea)</option>
              <option value="tw">TW (Taiwan)</option>
            </select>
          </label>

          <div className="two-col">
            <label>
              {t.selectCharacter.firstNameLabel}
              <input
                type="text"
                placeholder={t.selectCharacter.firstNamePlaceholder}
                value={firstName}
                onChange={(e) => setFirstName(e.target.value)}
                disabled={loading}
                maxLength={24}
                autoComplete="off"
                autoFocus
                required
              />
            </label>

            <label>
              {t.selectCharacter.lastNameLabel}
              <input
                type="text"
                placeholder={t.selectCharacter.lastNamePlaceholder}
                value={lastName}
                onChange={(e) => setLastName(e.target.value)}
                disabled={loading}
                maxLength={24}
                autoComplete="off"
                required
              />
            </label>
          </div>

          {error && (
            <div className="alert-error" role="alert">
              {error}
            </div>
          )}

          <button type="submit" className="btn-primary" disabled={loading}>
            {loading ? t.selectCharacter.submittingButton : t.selectCharacter.submitButton}
          </button>
        </form>
      </div>
    </main>
  );
};
