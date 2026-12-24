import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Button } from "../components/Ui";
import { config } from "../config";
import { copyByTone } from "../copy";
import { track } from "../lib/analytics";
import { readUtm } from "../lib/utm";
import { api } from "../api/client";
import type { AvatarOption } from "../types";

const pickAvatarBackground = (avatarId: string) => {
  const palettes = [
    "linear-gradient(135deg, #18335f 0%, #2b89b6 55%, #9aeaff 100%)",
    "linear-gradient(135deg, #3a245f 0%, #6e3da0 55%, #9a8cff 100%)",
    "linear-gradient(135deg, #4a2d1c 0%, #8d5230 55%, #f0b87a 100%)"
  ];
  const hash = [...avatarId].reduce((acc, ch) => acc + ch.charCodeAt(0), 0);
  return palettes[hash % palettes.length];
};

const initials = (name: string) => {
  const words = name
    .split(/[ ,.-]+/)
    .map((part) => part.trim())
    .filter(Boolean);
  return words
    .slice(0, 2)
    .map((w) => w[0]?.toUpperCase() ?? "")
    .join("") || "AV";
};

export const LandingPage = () => {
  const copy = copyByTone[config.copyTone];
  const utm = readUtm();
  const [avatars, setAvatars] = useState<AvatarOption[]>([]);

  const onStartOrder = () => {
    track("landing_cta_click", { utm });
  };

  const scrollToAvatars = () => {
    document.getElementById("avatars")?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  useEffect(() => {
    let mounted = true;
    api
      .getVideoAssets()
      .then((data) => {
        if (!mounted) return;
        setAvatars((data.avatars ?? []).slice(0, 3));
      })
      .catch(() => {
        // Landing renders fine without avatars.
      });
    return () => { mounted = false; };
  }, []);

  return (
    <main className="container landing">

      {/* ── Hero ────────────────────────────────── */}
      <section className="hero">
        <div className="hero-ornament" aria-hidden="true">✦ ✧ ✦</div>
        <h1>{copy.heroTitle}</h1>
        <p className="hero-sub">{copy.heroSubtitle}</p>
        <div className="row hero-cta-row">
          <Link className="btn btn-primary btn-cta-pulse" to="/order" onClick={onStartOrder}>
            {copy.launchBot}
          </Link>
          <Button variant="secondary" onClick={scrollToAvatars}>
            {copy.watchExamples}
          </Button>
        </div>
      </section>

      {/* ── Trust badges ─────────────────────────── */}
      <section className="trust-row">
        {copy.trust.map((item) => (
          <div key={item.label} className="trust-badge">
            <span className="trust-icon">{item.icon}</span>
            <span className="trust-label">{item.label}</span>
          </div>
        ))}
      </section>

      {/* ── How it works ─────────────────────────── */}
      <section className="landing-section">
        <h2 className="section-title">Как это работает</h2>
        <div className="how-grid">
          {copy.howItWorks.map((step) => (
            <div key={step.num} className="how-card">
              <span className="how-num">{step.num}</span>
              <p className="how-title">{step.title}</p>
              <p className="how-desc">{step.desc}</p>
            </div>
          ))}
        </div>
        <div className="how-cta">
          <Link className="btn btn-primary" to="/order" onClick={onStartOrder}>
            Попробовать прямо сейчас — превью бесплатно
          </Link>
        </div>
      </section>

      {/* ── Avatars showcase ─────────────────────── */}
      <section className="landing-section" id="avatars">
        <h2 className="section-title">Выберите аватара</h2>
        <p className="section-sub">Каждый персонаж озвучивает ваш текст своим голосом</p>
        <div className="grid3">
          {avatars.length ? (
            avatars.map((avatar) => (
              <article key={avatar.id} className="avatar-showcase-card">
                <div className="landing-avatar" style={{ background: pickAvatarBackground(avatar.id) }}>
                  <div className="landing-avatar-badge">{initials(avatar.name)}</div>
                  <p className="landing-avatar-title">{avatar.name}</p>
                  <p className="landing-avatar-meta">Демо-персонаж</p>
                </div>
                <Link className="btn btn-secondary" to="/order">
                  Выбрать в мастере
                </Link>
              </article>
            ))
          ) : (
            <article className="avatar-showcase-card">
              <div className="landing-avatar" style={{ background: "linear-gradient(135deg,#18335f,#2b89b6)" }}>
                <div className="landing-avatar-badge">AV</div>
                <p className="landing-avatar-title">Ваш аватар</p>
                <p className="landing-avatar-meta">Откройте мастер для выбора</p>
              </div>
              <Link className="btn btn-secondary" to="/order">Открыть мастер</Link>
            </article>
          )}
        </div>
      </section>

      {/* ── Use cases ────────────────────────────── */}
      <section className="landing-section">
        <h2 className="section-title">Для каких поводов подходит</h2>
        <div className="usecase-grid">
          {copy.useCases.map((uc) => (
            <div key={uc.title} className="usecase-card">
              <span className="usecase-icon">{uc.icon}</span>
              <p className="usecase-title">{uc.title}</p>
              <p className="usecase-desc">{uc.desc}</p>
            </div>
          ))}
        </div>
      </section>

      {/* ── Benefits ─────────────────────────────── */}
      <section className="landing-section benefits-section">
        <h2 className="section-title">Почему это работает</h2>
        <div className="benefits-grid">
          {copy.benefits.map((b) => (
            <div key={b.title} className="benefit-card">
              <span className="benefit-icon">{b.icon}</span>
              <div>
                <p className="benefit-title">{b.title}</p>
                <p className="benefit-desc">{b.desc}</p>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* ── Price ────────────────────────────────── */}
      <section className="landing-section price-section">
        <h2 className="section-title">Один простой тариф</h2>
        <div className="price-card">
          <p className="price">490 ₽</p>
          <p className="price-desc">За полный ролик с аватаром, без водяных знаков, в формате mp4.</p>
          <ul className="price-list">
            <li>✓ Превью с голосом — бесплатно</li>
            <li>✓ Финальное видео 20–40 сек</li>
            <li>✓ Можно скачать и переслать</li>
            <li>✓ Правки текста до оплаты</li>
          </ul>
          <Link className="btn btn-primary btn-cta-pulse" to="/order" onClick={onStartOrder}>
            Начать — это бесплатно
          </Link>
        </div>
      </section>

      {/* ── FAQ ──────────────────────────────────── */}
      <section className="landing-section">
        <h2 className="section-title">Частые вопросы</h2>
        <div className="faq-list">
          {copy.faq.map((f) => (
            <details key={f.q} className="faq-item">
              <summary className="faq-question">{f.q}</summary>
              <p className="faq-answer">{f.a}</p>
            </details>
          ))}
        </div>
      </section>

      {/* ── Bottom CTA ───────────────────────────── */}
      <section className="hero hero-bottom">
        <p className="hero-bottom-label">Попробуйте прямо сейчас — превью бесплатно</p>
        <Link className="btn btn-primary btn-cta-pulse" to="/order" onClick={onStartOrder}>
          Создать поздравление
        </Link>
      </section>

    </main>
  );
};
