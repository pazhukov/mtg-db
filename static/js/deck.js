(function () {
  "use strict";

  const STORAGE_KEY = "mtg_deck";

  function getDeck() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      const parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed : [];
    } catch {
      return [];
    }
  }

  function saveDeck(cards) {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(cards));
    updateNavBadge();
  }

  function totalCardCount(cards) {
    return cards.reduce((sum, card) => sum + (card.count || 0), 0);
  }

  function addToDeck(card, count) {
    const qty = Math.max(1, parseInt(count, 10) || 1);
    const deck = getDeck();
    const existing = deck.find((entry) => entry.id === card.id);

    const entry = {
      id: card.id,
      name: card.name,
      count: qty,
      legalities: card.legalities || {},
      prices: card.prices || {},
    };

    if (existing) {
      existing.count += qty;
      existing.name = entry.name;
      existing.legalities = entry.legalities;
      existing.prices = entry.prices;
    } else {
      deck.push(entry);
    }

    saveDeck(deck);
    return totalCardCount(deck);
  }

  function clearDeck() {
    localStorage.removeItem(STORAGE_KEY);
    updateNavBadge();
  }

  function formatLabel(format) {
    return format.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
  }

  function computeDeckLegality(cards) {
    if (!cards.length) {
      return [];
    }

    const formats = new Set();
    cards.forEach((card) => {
      if (card.legalities) {
        Object.keys(card.legalities).forEach((format) => formats.add(format));
      }
    });

    return [...formats].sort().map((format) => ({
      format,
      label: formatLabel(format),
      legal: cards.every(
        (card) => card.legalities && card.legalities[format] === "legal"
      ),
    }));
  }

  function computeDeckPrice(cards) {
    let total = 0;
    let missing = 0;

    cards.forEach((card) => {
      const usd = card.prices && card.prices.usd ? parseFloat(card.prices.usd) : NaN;
      if (!Number.isNaN(usd)) {
        total += usd * card.count;
      } else {
        missing += card.count;
      }
    });

    return { total, missing };
  }

  function updateNavBadge() {
    const badge = document.getElementById("deck-nav-badge");
    if (!badge) {
      return;
    }

    const count = totalCardCount(getDeck());
    badge.textContent = count > 0 ? String(count) : "";
    badge.hidden = count === 0;
  }

  function initAddToDeck() {
    const panel = document.getElementById("add-to-deck");
    const dataEl = document.getElementById("deck-card-data");
    if (!panel || !dataEl) {
      return;
    }

    let card;
    try {
      card = JSON.parse(dataEl.textContent);
    } catch {
      return;
    }

    const countInput = document.getElementById("deck-count");
    const addBtn = document.getElementById("deck-add-btn");
    const msg = document.getElementById("deck-add-msg");

    addBtn.addEventListener("click", () => {
      const total = addToDeck(card, countInput.value);
      msg.hidden = false;
      msg.textContent = `Added to deck (${total} cards total).`;
      msg.className = "deck-add-msg deck-add-msg-success";
    });
  }

  function renderDeckPage() {
    const page = document.getElementById("deck-page");
    if (!page) {
      return;
    }

    const listEl = document.getElementById("deck-card-list");
    const emptyEl = document.getElementById("deck-empty");
    const summaryEl = document.getElementById("deck-summary");
    const legalityEl = document.getElementById("deck-legality");
    const priceEl = document.getElementById("deck-total-price");
    const priceNoteEl = document.getElementById("deck-price-note");
    const clearBtn = document.getElementById("deck-clear-btn");

    function render() {
      const deck = getDeck();
      const unique = deck.length;
      const total = totalCardCount(deck);

      summaryEl.textContent =
        total === 0
          ? "Deck is empty"
          : `${total} card${total !== 1 ? "s" : ""} (${unique} unique)`;

      listEl.innerHTML = "";
      emptyEl.hidden = deck.length > 0;
      clearBtn.disabled = deck.length === 0;

      deck.sort((a, b) => a.name.localeCompare(b.name));

      deck.forEach((card) => {
        const li = document.createElement("li");
        li.className = "deck-card-row";

        const countSpan = document.createElement("span");
        countSpan.className = "deck-card-count";
        countSpan.textContent = `${card.count}x`;

        const link = document.createElement("a");
        link.href = `/cards/${encodeURIComponent(card.id)}`;
        link.textContent = card.name;

        li.append(countSpan, link);
        listEl.appendChild(li);
      });

      const legality = computeDeckLegality(deck);
      legalityEl.innerHTML = "";

      if (!legality.length) {
        legalityEl.innerHTML = '<p class="empty-state">Add cards to check legality.</p>';
      } else {
        legality.forEach(({ format, label, legal }) => {
          const row = document.createElement("div");
          row.className = "legality-item deck-legality-item";

          const name = document.createElement("span");
          name.className = "legality-format";
          name.textContent = label;

          const status = document.createElement("span");
          status.className = `legality-status ${legal ? "legality-legal deck-status-legal" : "legality-not_legal deck-status-illegal"}`;
          status.textContent = legal ? "Legal" : "Not legal";

          row.append(name, status);
          legalityEl.appendChild(row);
        });
      }

      const { total: priceTotal, missing } = computeDeckPrice(deck);
      priceEl.textContent = `$${priceTotal.toFixed(2)}`;

      if (missing > 0) {
        priceNoteEl.hidden = false;
        priceNoteEl.textContent = `${missing} card${missing !== 1 ? "s" : ""} without USD price excluded from total.`;
      } else {
        priceNoteEl.hidden = true;
        priceNoteEl.textContent = "";
      }
    }

    clearBtn.addEventListener("click", () => {
      if (getDeck().length && !window.confirm("Clear entire deck?")) {
        return;
      }
      clearDeck();
      render();
    });

    render();
  }

  document.addEventListener("DOMContentLoaded", () => {
    updateNavBadge();
    initAddToDeck();
    renderDeckPage();
  });

  window.MtgDeck = {
    getDeck,
    addToDeck,
    clearDeck,
    updateNavBadge,
  };
})();
