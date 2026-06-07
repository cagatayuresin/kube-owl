/**
 * KubeOwl — promptfoo Cached Provider
 *
 * UI karşılaştırmasından gelen cevapları kullanır.
 * Yeni API çağrısı yapmaz; sadece kaydedilmiş cevabı döndürür.
 *
 * Config parametreleri:
 *   answersFile  - Cevapların bulunduğu JSON dosya yolu
 *   modelKey     - JSON içindeki model anahtarı (ör: "gpt-oss:120b-cloud")
 */
const fs = require('fs');

module.exports = {
    async callApi(prompt, context) {
        const { answersFile, modelKey } = context.config || {};

        if (!answersFile || !modelKey) {
            return { output: 'Hata: answersFile veya modelKey eksik.' };
        }

        try {
            const raw = fs.readFileSync(answersFile, 'utf8');
            const data = JSON.parse(raw);
            const answer = data[modelKey];

            if (answer === null || answer === undefined) {
                return { output: '(Bu model için cevap alınamadı)' };
            }

            return { output: String(answer) };
        } catch (e) {
            return { output: `Cache okuma hatası: ${e.message}` };
        }
    }
};
