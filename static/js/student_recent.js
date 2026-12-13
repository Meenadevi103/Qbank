(function (window) {
    const PREFIX = 'rpv_recent_';
    const MAX_RECENT = 50;

    function safeGet(key) {
        try {
            const raw = window.localStorage.getItem(PREFIX + key);
            const parsed = raw ? JSON.parse(raw) : [];
            return Array.isArray(parsed) ? parsed.map(String) : [];
        } catch (e) {
            return [];
        }
    }

    function safeSet(key, list) {
        try {
            window.localStorage.setItem(PREFIX + key, JSON.stringify(list.slice(0, MAX_RECENT)));
        } catch (e) {
            // Ignore storage quota or private mode errors
        }
    }

    function record(scopeKey, id) {
        if (!scopeKey || id === undefined || id === null || String(id) === '') return;
        const val = String(id);
        const list = safeGet(scopeKey).filter(x => x !== val);
        list.unshift(val);
        safeSet(scopeKey, list);
    }

    function indexSelect(selectEl) {
        if (!selectEl) return;
        Array.from(selectEl.options).forEach((opt, idx) => {
            if (opt.value !== '' && opt.dataset.origOrder === undefined) {
                opt.dataset.origOrder = String(idx);
            }
        });
    }

    function sortSelect(selectEl, scopeKey) {
        if (!selectEl) return;
        indexSelect(selectEl);
        const currentVal = selectEl.value;
        const placeholder = selectEl.querySelector('option[value=""]');
        const itemOpts = Array.from(selectEl.options).filter(o => o.value !== '');
        const recent = scopeKey ? safeGet(scopeKey) : [];
        const rankMap = new Map(recent.map((id, idx) => [id, idx]));

        itemOpts.sort((a, b) => {
            const ra = rankMap.has(a.value) ? rankMap.get(a.value) : Number.MAX_SAFE_INTEGER;
            const rb = rankMap.has(b.value) ? rankMap.get(b.value) : Number.MAX_SAFE_INTEGER;
            if (ra !== rb) return ra - rb;
            return Number(a.dataset.origOrder || 0) - Number(b.dataset.origOrder || 0);
        });

        selectEl.innerHTML = '';
        if (placeholder) selectEl.appendChild(placeholder);
        itemOpts.forEach(o => selectEl.appendChild(o));
        selectEl.value = currentVal;
    }

    function sortCards(container) {
        if (!container) return;
        const scopeKey = container.dataset.recentContainer;
        if (!scopeKey) return;

        const children = Array.from(container.children);
        const tracked = [];
        const fixed = [];
        children.forEach((el, idx) => {
            if (el.dataset.recentId) {
                el.dataset.origOrder = String(idx);
                tracked.push(el);
            } else {
                fixed.push(el);
            }
        });

        const recent = safeGet(scopeKey);
        const rankMap = new Map(recent.map((id, idx) => [id, idx]));

        tracked.sort((a, b) => {
            const idA = String(a.dataset.recentId);
            const idB = String(b.dataset.recentId);
            const ra = rankMap.has(idA) ? rankMap.get(idA) : Number.MAX_SAFE_INTEGER;
            const rb = rankMap.has(idB) ? rankMap.get(idB) : Number.MAX_SAFE_INTEGER;
            if (ra !== rb) return ra - rb;
            return Number(a.dataset.origOrder || 0) - Number(b.dataset.origOrder || 0);
        });

        tracked.forEach(el => {
            container.appendChild(el);
            if (!el.dataset.recentBound) {
                el.dataset.recentBound = '1';
                el.addEventListener('click', () => {
                    record(scopeKey, el.dataset.recentId);
                });
            }
        });
        fixed.forEach(el => container.appendChild(el));
    }

    function attachSearchSuggestions(inputEl, boxEl, buildUrl, onSelect) {
        if (!inputEl || !boxEl) return;
        let timer = null;

        inputEl.addEventListener('input', () => {
            clearTimeout(timer);
            const q = inputEl.value.trim();
            if (!q) {
                boxEl.classList.add('hidden');
                boxEl.innerHTML = '';
                return;
            }
            timer = setTimeout(async () => {
                try {
                    const resp = await fetch(buildUrl(q));
                    const raw = await resp.json();
                    const items = Array.isArray(raw) ? raw.slice(0, 4) : [];
                    boxEl.innerHTML = '';
                    if (!items.length) {
                        boxEl.classList.add('hidden');
                        return;
                    }
                    items.forEach(item => {
                        const row = document.createElement(onSelect ? 'button' : 'a');
                        if (onSelect) {
                            row.type = 'button';
                            row.addEventListener('click', () => {
                                boxEl.classList.add('hidden');
                                onSelect(item);
                            });
                        } else {
                            row.href = item.url;
                        }
                        row.className = 'w-full text-left flex items-center justify-between gap-2 px-4 py-3 hover:bg-surface-container-low text-on-surface no-underline border-b border-outline-variant last:border-b-0 text-sm bg-transparent border-x-0 border-t-0 cursor-pointer';
                        row.innerHTML = `<span class="font-medium truncate">${item.label}</span><span class="px-2 py-0.5 rounded-full text-xs bg-secondary-container text-on-secondary-container shrink-0">${item.category}</span>`;
                        boxEl.appendChild(row);
                    });
                    boxEl.classList.remove('hidden');
                } catch (e) {
                    boxEl.classList.add('hidden');
                }
            }, 160);
        });

        inputEl.addEventListener('keydown', (e) => {
            if (e.key === 'Escape') {
                boxEl.classList.add('hidden');
            }
        });

        document.addEventListener('click', (e) => {
            if (!boxEl.contains(e.target) && e.target !== inputEl) {
                boxEl.classList.add('hidden');
            }
        });
    }

    document.addEventListener('DOMContentLoaded', () => {
        document.querySelectorAll('[data-recent-container]').forEach(sortCards);
    });

    window.RpvRecent = {
        getList: safeGet,
        record: record,
        indexSelect: indexSelect,
        sortSelect: sortSelect,
        sortCards: sortCards,
    };
    window.RpvSearchSuggest = {
        attach: attachSearchSuggestions,
    };
})(window);

