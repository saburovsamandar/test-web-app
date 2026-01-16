const tg = window.Telegram.WebApp;
tg.expand();

// Xavfsizlik: Boshqa oyna (Tab) ga o'tsa yoki minimizatsiya qilsa
document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
        tg.sendData(JSON.stringify({status: "cheat", message: "Oynani tark etdi"}));
        tg.close();
    }
});

// Nusxa ko'chirishni taqiqlash
document.addEventListener('copy', (e) => e.preventDefault());
document.addEventListener('selectstart', (e) => e.preventDefault());

async function loadQuestions() {
    // Haqiqiy loyihada bu yerda fetch('/api/questions') bo'ladi
    // Hozircha oddiy simulyatsiya
    console.log("Savollar yuklanmoqda...");
}

function finishTest(answer) {
    tg.sendData(JSON.stringify({status: "completed", answer: answer}));
    tg.close();
}