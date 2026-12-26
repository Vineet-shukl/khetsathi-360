/* Optional mailbox-ownership proof. No account fields, codes or challenge IDs
 * are stored locally or sent to the translation service. */
(() => {
  "use strict";
  const words = {
    en: [
      "Email verification protects account recovery. The mobile number is not verified. No SMS is sent. The email provider processes your address and verification code. Use an email inbox you control. Never share your code. Wait at least 1 minute before requesting another code. Sending limits apply.",
      "Recovery email", "8-digit email code", "Send email code",
      "If eligible, a code will arrive by email. Check spam. Valid for 10 minutes.",
      "Forgot PIN?", "Reset PIN with your verified email", "Mobile number", "New six-digit PIN", "Reset PIN", "Back to sign in",
      "PIN reset. Sign in with your new PIN. Earlier sessions are revoked.",
      "Add verified recovery email", "Current PIN", "Verify recovery email",
      "Recovery email is verified. Replacing it is not available here.",
      "Fill in valid fields, and request a fresh code if you changed the phone or email.",
      "Unable to verify. Check your details or request another code.",
      "Email verification is temporarily unavailable. Existing accounts and guest tools still work.",
      "Network error. Please try again."
    ],
    hi: [
      "ईमेल सत्यापन खाता वापस पाने में मदद करता है। मोबाइल नंबर सत्यापित नहीं है। SMS नहीं भेजा जाता। ईमेल सेवा आपका पता और सत्यापन कोड संसाधित करती है। उसी ईमेल पते का उपयोग करें जिसका इनबॉक्स आपके नियंत्रण में हो। कोड किसी को न बताएं। दूसरा कोड माँगने से पहले कम से कम 1 मिनट रुकें। कोड भेजने की सीमा लागू है।",
      "खाता वापस पाने का ईमेल", "8 अंक का ईमेल कोड", "ईमेल कोड भेजें",
      "यदि अनुरोध योग्य है, तो ईमेल में कोड आएगा। स्पैम फ़ोल्डर भी देखें। यह 10 मिनट तक मान्य है।",
      "PIN भूल गए?", "सत्यापित ईमेल से PIN बदलें", "मोबाइल नंबर", "नया छह अंकों का PIN", "PIN बदलें", "साइन इन पर लौटें",
      "PIN बदल गया है। नए PIN से साइन इन करें। पुराने सत्र रद्द हो गए हैं।",
      "खाता वापस पाने का ईमेल सत्यापित करें", "वर्तमान PIN", "ईमेल सत्यापित करें",
      "ईमेल सत्यापित है। उसे यहाँ बदला नहीं जा सकता।",
      "सही जानकारी भरें। फ़ोन या ईमेल बदला है तो नया कोड माँगें।",
      "सत्यापन नहीं हो सका। जानकारी जाँचें या नया कोड माँगें।",
      "ईमेल सत्यापन अभी उपलब्ध नहीं है। पुराने खाते और अतिथि सुविधाएँ उपलब्ध हैं।",
      "नेटवर्क त्रुटि। फिर से प्रयास करें।"
    ],
    mr: [
      "ईमेल पडताळणी खाते परत मिळवण्यास मदत करते. मोबाईल क्रमांक पडताळलेला नाही. SMS पाठवला जात नाही. ईमेल सेवा तुमचा पत्ता व पडताळणी कोड हाताळते. तुमच्या ताब्यात असलेले ईमेल खाते वापरा. कोड कोणालाही सांगू नका. दुसरा कोड मागण्यापूर्वी किमान 1 मिनिट थांबा. कोड पाठवण्यावर मर्यादा आहे.",
      "खाते पुनर्प्राप्तीसाठी ईमेल", "8 अंकी ईमेल कोड", "ईमेल कोड पाठवा",
      "पात्र असल्यास ईमेलमध्ये कोड येईल. स्पॅम तपासा. 10 मिनिटे वैध.",
      "PIN विसरलात?", "पडताळलेल्या ईमेलने PIN बदला", "मोबाईल क्रमांक", "नवीन सहा अंकी PIN", "PIN बदला", "साइन इनकडे परत",
      "PIN बदलला. नवीन PIN ने साइन इन करा. जुनी सत्रे रद्द झाली.",
      "पुनर्प्राप्तीसाठी पडताळलेला ईमेल जोडा", "सध्याचा PIN", "ईमेल पडताळा",
      "ईमेल पडताळला आहे. येथे तो बदलता येत नाही.",
      "योग्य माहिती भरा. फोन किंवा ईमेल बदलल्यास नवीन कोड मागवा.",
      "पडताळणी झाली नाही. माहिती तपासा किंवा नवीन कोड मागवा.",
      "ईमेल पडताळणी तात्पुरती उपलब्ध नाही. विद्यमान खाती व अतिथी सुविधा चालू आहेत.",
      "नेटवर्क त्रुटी. पुन्हा प्रयत्न करा."
    ],
    pa: [
      "ਈਮੇਲ ਪੁਸ਼ਟੀ ਖਾਤਾ ਮੁੜ ਪ੍ਰਾਪਤ ਕਰਨ ਵਿੱਚ ਮਦਦ ਕਰਦੀ ਹੈ। ਮੋਬਾਈਲ ਨੰਬਰ ਦੀ ਪੁਸ਼ਟੀ ਨਹੀਂ ਹੁੰਦੀ। SMS ਨਹੀਂ ਭੇਜਿਆ ਜਾਂਦਾ। ਈਮੇਲ ਸੇਵਾ ਤੁਹਾਡਾ ਪਤਾ ਅਤੇ ਪੁਸ਼ਟੀ ਕੋਡ ਸੰਭਾਲਦੀ ਹੈ। ਉਹੀ ਈਮੇਲ ਖਾਤਾ ਵਰਤੋ ਜਿਸ ਦਾ ਇਨਬਾਕਸ ਤੁਹਾਡੇ ਕੰਟਰੋਲ ਵਿੱਚ ਹੈ। ਕੋਡ ਕਿਸੇ ਨੂੰ ਨਾ ਦੱਸੋ। ਹੋਰ ਕੋਡ ਮੰਗਣ ਤੋਂ ਪਹਿਲਾਂ ਘੱਟੋ-ਘੱਟ 1 ਮਿੰਟ ਉਡੀਕ ਕਰੋ। ਕੋਡ ਭੇਜਣ ਦੀ ਸੀਮਾ ਲਾਗੂ ਹੈ।",
      "ਖਾਤਾ ਮੁੜ ਪ੍ਰਾਪਤ ਕਰਨ ਲਈ ਈਮੇਲ", "8 ਅੰਕਾਂ ਦਾ ਈਮੇਲ ਕੋਡ", "ਈਮੇਲ ਕੋਡ ਭੇਜੋ",
      "ਜੇ ਬੇਨਤੀ ਯੋਗ ਹੈ ਤਾਂ ਕੋਡ ਈਮੇਲ ਰਾਹੀਂ ਆਵੇਗਾ। ਸਪੈਮ ਵੀ ਦੇਖੋ। 10 ਮਿੰਟ ਲਈ ਵੈਧ ਹੈ।",
      "PIN ਭੁੱਲ ਗਏ?", "ਪੁਸ਼ਟੀ ਕੀਤੀ ਈਮੇਲ ਨਾਲ PIN ਬਦਲੋ", "ਮੋਬਾਈਲ ਨੰਬਰ", "ਨਵਾਂ ਛੇ ਅੰਕਾਂ ਦਾ PIN", "PIN ਬਦਲੋ", "ਸਾਈਨ ਇਨ ਵੱਲ ਮੁੜੋ",
      "PIN ਬਦਲ ਗਿਆ। ਨਵੇਂ PIN ਨਾਲ ਸਾਈਨ ਇਨ ਕਰੋ। ਪੁਰਾਣੇ ਸੈਸ਼ਨ ਰੱਦ ਹੋ ਗਏ ਹਨ।",
      "ਮੁੜ ਪ੍ਰਾਪਤੀ ਲਈ ਪੁਸ਼ਟੀ ਕੀਤੀ ਈਮੇਲ ਜੋੜੋ", "ਮੌਜੂਦਾ PIN", "ਈਮੇਲ ਦੀ ਪੁਸ਼ਟੀ ਕਰੋ",
      "ਈਮੇਲ ਦੀ ਪੁਸ਼ਟੀ ਹੋ ਗਈ ਹੈ। ਇੱਥੇ ਇਸ ਨੂੰ ਬਦਲ ਨਹੀਂ ਸਕਦੇ।",
      "ਸਹੀ ਜਾਣਕਾਰੀ ਭਰੋ। ਫ਼ੋਨ ਜਾਂ ਈਮੇਲ ਬਦਲੀ ਹੈ ਤਾਂ ਨਵਾਂ ਕੋਡ ਮੰਗੋ।",
      "ਪੁਸ਼ਟੀ ਨਹੀਂ ਹੋਈ। ਜਾਣਕਾਰੀ ਜਾਂਚੋ ਜਾਂ ਨਵਾਂ ਕੋਡ ਮੰਗੋ।",
      "ਈਮੇਲ ਪੁਸ਼ਟੀ ਅਸਥਾਈ ਤੌਰ 'ਤੇ ਉਪਲਬਧ ਨਹੀਂ ਹੈ। ਮੌਜੂਦਾ ਖਾਤੇ ਅਤੇ ਮਹਿਮਾਨ ਸਹੂਲਤਾਂ ਚੱਲਦੀਆਂ ਹਨ।",
      "ਨੈੱਟਵਰਕ ਗਲਤੀ। ਫਿਰ ਕੋਸ਼ਿਸ਼ ਕਰੋ।"
    ],
    bn: [
      "ইমেল যাচাই অ্যাকাউন্ট পুনরুদ্ধারে সাহায্য করে। মোবাইল নম্বর যাচাই করা হয় না। SMS পাঠানো হয় না। ইমেল সেবা আপনার ঠিকানা ও যাচাইকরণ কোড প্রক্রিয়া করে। আপনার নিয়ন্ত্রণে থাকা ইমেল অ্যাকাউন্ট ব্যবহার করুন। কোড কাউকে দেবেন না। আরেকটি কোড চাওয়ার আগে অন্তত 1 মিনিট অপেক্ষা করুন। কোড পাঠানোর সীমা প্রযোজ্য।",
      "অ্যাকাউন্ট পুনরুদ্ধারের ইমেল", "8 অঙ্কের ইমেল কোড", "ইমেল কোড পাঠান",
      "যোগ্য হলে ইমেলে কোড আসবে। স্প্যামও দেখুন। 10 মিনিট পর্যন্ত বৈধ।",
      "PIN ভুলে গেছেন?", "যাচাই করা ইমেল দিয়ে PIN বদলান", "মোবাইল নম্বর", "নতুন ছয় অঙ্কের PIN", "PIN বদলান", "সাইন ইনে ফিরুন",
      "PIN বদলেছে। নতুন PIN দিয়ে সাইন ইন করুন। আগের সেশনগুলি বাতিল হয়েছে।",
      "পুনরুদ্ধারের জন্য যাচাইকৃত ইমেল যোগ করুন", "বর্তমান PIN", "ইমেল যাচাই করুন",
      "ইমেল যাচাই হয়েছে। এখানে সেটি বদলানো যাবে না।",
      "সঠিক তথ্য দিন। ফোন বা ইমেল বদলালে নতুন কোড চাইুন।",
      "যাচাই করা যায়নি। তথ্য দেখুন অথবা নতুন কোড চাইুন।",
      "ইমেল যাচাই সাময়িকভাবে উপলব্ধ নয়। বর্তমান অ্যাকাউন্ট ও অতিথি সুবিধা চালু আছে।",
      "নেটওয়ার্ক ত্রুটি। আবার চেষ্টা করুন।"
    ],
    gu: [
      "ઈમેલ ચકાસણી ખાતું પાછું મેળવવામાં મદદ કરે છે. મોબાઇલ નંબર ચકાસાતો નથી. SMS મોકલાતો નથી. ઈમેલ સેવા તમારું સરનામું અને ચકાસણી કોડ સંભાળે છે. જે ઈમેલ ખાતું તમારા નિયંત્રણમાં હોય તેનો ઉપયોગ કરો. કોડ કોઈને જણાવશો નહીં. બીજો કોડ માગતાં પહેલાં ઓછામાં ઓછી 1 મિનિટ રાહ જુઓ. કોડ મોકલવા પર મર્યાદા છે.",
      "ખાતું પાછું મેળવવા ઈમેલ", "8 અંકનો ઈમેલ કોડ", "ઈમેલ કોડ મોકલો",
      "જો વિનંતી યોગ્ય હોય તો ઈમેલમાં કોડ આવશે. સ્પામ પણ તપાસો. 10 મિનિટ માન્ય છે.",
      "PIN ભૂલી ગયા?", "ચકાસેલા ઈમેલથી PIN બદલો", "મોબાઇલ નંબર", "નવો છ અંકનો PIN", "PIN બદલો", "સાઇન ઇન પર પાછા જાઓ",
      "PIN બદલાયો. નવા PIN થી સાઇન ઇન કરો. જૂના સત્રો રદ થયા.",
      "પુનઃપ્રાપ્તિ માટે ચકાસેલો ઈમેલ ઉમેરો", "હાલનો PIN", "ઈમેલ ચકાસો",
      "ઈમેલ ચકાસાઈ ગયો છે. અહીં તેને બદલી શકાતો નથી.",
      "યોગ્ય માહિતી દાખલ કરો. ફોન કે ઈમેલ બદલ્યો હોય તો નવો કોડ માગો.",
      "ચકાસણી થઈ નથી. માહિતી તપાસો કે નવો કોડ માગો.",
      "ઈમેલ ચકાસણી અસ્થાયી રીતે ઉપલબ્ધ નથી. હાલના ખાતાં અને મહેમાન સુવિધાઓ ચાલુ છે.",
      "નેટવર્ક ભૂલ. ફરી પ્રયાસ કરો."
    ],
    kn: [
      "ಇಮೇಲ್ ಪರಿಶೀಲನೆ ಖಾತೆಯನ್ನು ಮರುಪಡೆಯಲು ಸಹಾಯ ಮಾಡುತ್ತದೆ. ಮೊಬೈಲ್ ಸಂಖ್ಯೆ ಪರಿಶೀಲಿಸಲಾಗುವುದಿಲ್ಲ. SMS ಕಳುಹಿಸುವುದಿಲ್ಲ. ಇಮೇಲ್ ಸೇವೆ ನಿಮ್ಮ ವಿಳಾಸ ಮತ್ತು ಪರಿಶೀಲನಾ ಕೋಡ್ ಅನ್ನು ಸಂಸ್ಕರಿಸುತ್ತದೆ. ನಿಮ್ಮ ನಿಯಂತ್ರಣದಲ್ಲಿರುವ ಇಮೇಲ್ ಖಾತೆಯನ್ನು ಬಳಸಿ. ಕೋಡ್ ಅನ್ನು ಯಾರಿಗೂ ತಿಳಿಸಬೇಡಿ. ಮತ್ತೊಂದು ಕೋಡ್ ಕೇಳುವ ಮೊದಲು ಕನಿಷ್ಠ 1 ನಿಮಿಷ ಕಾಯಿರಿ. ಕೋಡ್ ಕಳುಹಿಸುವುದಕ್ಕೆ ಮಿತಿ ಇದೆ.",
      "ಖಾತೆ ಮರುಪಡೆಯಲು ಇಮೇಲ್", "8 ಅಂಕಿಯ ಇಮೇಲ್ ಕೋಡ್", "ಇಮೇಲ್ ಕೋಡ್ ಕಳುಹಿಸಿ",
      "ಅರ್ಹ ವಿನಂತಿಯಾಗಿದ್ದರೆ ಇಮೇಲ್‌ನಲ್ಲಿ ಕೋಡ್ ಬರುತ್ತದೆ. ಸ್ಪ್ಯಾಮ್ ಪರಿಶೀಲಿಸಿ. 10 ನಿಮಿಷ ಮಾನ್ಯ.",
      "PIN ಮರೆತಿರಾ?", "ಪರಿಶೀಲಿಸಿದ ಇಮೇಲ್ ಮೂಲಕ PIN ಬದಲಾಯಿಸಿ", "ಮೊಬೈಲ್ ಸಂಖ್ಯೆ", "ಹೊಸ ಆರು ಅಂಕಿಯ PIN", "PIN ಬದಲಾಯಿಸಿ", "ಸೈನ್ ಇನ್‌ಗೆ ಹಿಂತಿರುಗಿ",
      "PIN ಬದಲಾಗಿದೆ. ಹೊಸ PIN ಬಳಸಿ ಸೈನ್ ಇನ್ ಮಾಡಿ. ಹಿಂದಿನ ಅವಧಿಗಳು ರದ್ದಾಗಿವೆ.",
      "ಮರುಪಡೆಯಲು ಪರಿಶೀಲಿಸಿದ ಇಮೇಲ್ ಸೇರಿಸಿ", "ಪ್ರಸ್ತುತ PIN", "ಇಮೇಲ್ ಪರಿಶೀಲಿಸಿ",
      "ಇಮೇಲ್ ಪರಿಶೀಲಿಸಲಾಗಿದೆ. ಇಲ್ಲಿ ಅದನ್ನು ಬದಲಾಯಿಸಲು ಸಾಧ್ಯವಿಲ್ಲ.",
      "ಸರಿಯಾದ ಮಾಹಿತಿ ನೀಡಿ. ಫೋನ್ ಅಥವಾ ಇಮೇಲ್ ಬದಲಿಸಿದರೆ ಹೊಸ ಕೋಡ್ ಕೇಳಿ.",
      "ಪರಿಶೀಲನೆ ಸಾಧ್ಯವಾಗಲಿಲ್ಲ. ವಿವರ ಪರಿಶೀಲಿಸಿ ಅಥವಾ ಹೊಸ ಕೋಡ್ ಕೇಳಿ.",
      "ಇಮೇಲ್ ಪರಿಶೀಲನೆ ತಾತ್ಕಾಲಿಕವಾಗಿ ಲಭ್ಯವಿಲ್ಲ. ಹಳೆಯ ಖಾತೆಗಳು ಮತ್ತು ಅತಿಥಿ ಸೌಲಭ್ಯಗಳು ಕಾರ್ಯನಿರ್ವಹಿಸುತ್ತವೆ.",
      "ನೆಟ್‌ವರ್ಕ್ ದೋಷ. ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ."
    ],
    ta: [
      "மின்னஞ்சல் சரிபார்ப்பு கணக்கை மீட்டெடுக்க உதவுகிறது. கைபேசி எண் சரிபார்க்கப்படாது. SMS அனுப்பப்படாது. மின்னஞ்சல் சேவை உங்கள் முகவரியையும் சரிபார்ப்புக் குறியீட்டையும் கையாளும். உங்கள் கட்டுப்பாட்டில் உள்ள மின்னஞ்சல் கணக்கைப் பயன்படுத்தவும். குறியீட்டை யாரிடமும் பகிர வேண்டாம். மற்றொரு குறியீட்டைக் கோருவதற்கு முன் குறைந்தது 1 நிமிடம் காத்திருக்கவும். குறியீடுகளை அனுப்புவதற்கான வரம்பு உண்டு.",
      "கணக்கை மீட்டெடுக்கும் மின்னஞ்சல்", "8 இலக்க மின்னஞ்சல் குறியீடு", "மின்னஞ்சல் குறியீட்டை அனுப்பவும்",
      "தகுதியான கோரிக்கையாக இருந்தால் மின்னஞ்சலில் குறியீடு வரும். தேவையற்ற அஞ்சல் கோப்புறையையும் பார்க்கவும். குறியீடு 10 நிமிடங்களுக்குச் செல்லுபடியாகும்.",
      "PIN மறந்துவிட்டதா?", "சரிபார்க்கப்பட்ட மின்னஞ்சல் மூலம் PIN மாற்றவும்", "கைபேசி எண்", "புதிய ஆறு இலக்க PIN", "PIN மாற்றவும்", "உள்நுழைவுக்குத் திரும்பவும்",
      "PIN மாற்றப்பட்டது. புதிய PIN மூலம் உள்நுழையவும். பழைய அமர்வுகள் ரத்து செய்யப்பட்டன.",
      "மீட்டெடுக்க சரிபார்க்கப்பட்ட மின்னஞ்சலைச் சேர்க்கவும்", "தற்போதைய PIN", "மின்னஞ்சலைச் சரிபார்க்கவும்",
      "மின்னஞ்சல் சரிபார்க்கப்பட்டுள்ளது. அதை இங்கே மாற்ற முடியாது.",
      "சரியான விவரங்களை உள்ளிடவும். கைபேசி அல்லது மின்னஞ்சலை மாற்றினால் புதிய குறியீட்டைக் கோரவும்.",
      "சரிபார்க்க முடியவில்லை. விவரங்களைச் சரிபார்க்கவும் அல்லது புதிய குறியீட்டைக் கோரவும்.",
      "மின்னஞ்சல் சரிபார்ப்பு தற்காலிகமாகக் கிடைக்கவில்லை. ஏற்கெனவே உள்ள கணக்குகளும் விருந்தினர் வசதிகளும் செயல்படும்.",
      "இணையப் பிழை. மீண்டும் முயலவும்."
    ],
    te: [
      "ఇమెయిల్ ధ్రువీకరణ ఖాతాను పునరుద్ధరించడానికి సహాయపడుతుంది. మొబైల్ నంబర్ ధ్రువీకరించబడదు. SMS పంపబడదు. ఇమెయిల్ సేవ మీ చిరునామా మరియు ధ్రువీకరణ కోడ్‌ను ప్రాసెస్ చేస్తుంది. మీ నియంత్రణలో ఉన్న ఇమెయిల్ ఖాతాను ఉపయోగించండి. కోడ్‌ను ఎవరితోనూ పంచుకోవద్దు. మరో కోడ్ కోరే ముందు కనీసం 1 నిమిషం వేచి ఉండండి. కోడ్‌లు పంపడంపై పరిమితులు ఉన్నాయి.",
      "ఖాతా పునరుద్ధరణ ఇమెయిల్", "8 అంకెల ఇమెయిల్ కోడ్", "ఇమెయిల్ కోడ్ పంపండి",
      "అర్హమైన అభ్యర్థన అయితే ఇమెయిల్‌లో కోడ్ వస్తుంది. స్పామ్ తనిఖీ చేయండి. 10 నిమిషాలు చెల్లుతుంది.",
      "PIN మర్చిపోయారా?", "ధ్రువీకరించిన ఇమెయిల్‌తో PIN మార్చండి", "మొబైల్ నంబర్", "కొత్త ఆరు అంకెల PIN", "PIN మార్చండి", "సైన్ ఇన్‌కు తిరిగి వెళ్లండి",
      "PIN మార్చబడింది. కొత్త PINతో సైన్ ఇన్ చేయండి. పాత సెషన్లు రద్దయ్యాయి.",
      "పునరుద్ధరణ కోసం ధ్రువీకరించిన ఇమెయిల్ జోడించండి", "ప్రస్తుత PIN", "ఇమెయిల్‌ను ధ్రువీకరించండి",
      "ఇమెయిల్ ధ్రువీకరించబడింది. ఇక్కడ దానిని మార్చలేరు.",
      "సరైన వివరాలు నమోదు చేయండి. ఫోన్ లేదా ఇమెయిల్ మారితే కొత్త కోడ్ కోరండి.",
      "ధ్రువీకరించలేకపోయాం. వివరాలు తనిఖీ చేయండి లేదా కొత్త కోడ్ కోరండి.",
      "ఇమెయిల్ ధ్రువీకరణ తాత్కాలికంగా అందుబాటులో లేదు. ఉన్న ఖాతాలు, అతిథి సదుపాయాలు పనిచేస్తాయి.",
      "నెట్‌వర్క్ లోపం. మళ్లీ ప్రయత్నించండి."
    ],
    ml: [
      "ഇമെയിൽ സ്ഥിരീകരണം അക്കൗണ്ട് വീണ്ടെടുക്കാൻ സഹായിക്കുന്നു. മൊബൈൽ നമ്പർ സ്ഥിരീകരിക്കുന്നില്ല. SMS അയക്കില്ല. ഇമെയിൽ സേവനം നിങ്ങളുടെ വിലാസവും സ്ഥിരീകരണ കോഡും കൈകാര്യം ചെയ്യുന്നു. നിങ്ങളുടെ നിയന്ത്രണത്തിലുള്ള ഇമെയിൽ അക്കൗണ്ട് ഉപയോഗിക്കുക. കോഡ് ആരോടും പങ്കുവയ്ക്കരുത്. മറ്റൊരു കോഡ് ആവശ്യപ്പെടുന്നതിന് മുമ്പ് കുറഞ്ഞത് 1 മിനിറ്റ് കാത്തിരിക്കുക. കോഡ് അയയ്ക്കുന്നതിന് പരിധിയുണ്ട്.",
      "അക്കൗണ്ട് വീണ്ടെടുക്കാനുള്ള ഇമെയിൽ", "8 അക്ക ഇമെയിൽ കോഡ്", "ഇമെയിൽ കോഡ് അയക്കുക",
      "അർഹമായ അഭ്യർത്ഥനയാണെങ്കിൽ ഇമെയിലിൽ കോഡ് എത്തും. സ്പാം പരിശോധിക്കുക. 10 മിനിറ്റ് സാധുത.",
      "PIN മറന്നോ?", "സ്ഥിരീകരിച്ച ഇമെയിൽ ഉപയോഗിച്ച് PIN മാറ്റുക", "മൊബൈൽ നമ്പർ", "പുതിയ ആറ് അക്ക PIN", "PIN മാറ്റുക", "സൈൻ ഇൻ ഭാഗത്തേക്ക് മടങ്ങുക",
      "PIN മാറ്റി. പുതിയ PIN ഉപയോഗിച്ച് സൈൻ ഇൻ ചെയ്യുക. പഴയ സെഷനുകൾ റദ്ദാക്കി.",
      "വീണ്ടെടുക്കാൻ സ്ഥിരീകരിച്ച ഇമെയിൽ ചേർക്കുക", "നിലവിലെ PIN", "ഇമെയിൽ സ്ഥിരീകരിക്കുക",
      "ഇമെയിൽ സ്ഥിരീകരിച്ചു. ഇവിടെ അത് മാറ്റാൻ കഴിയില്ല.",
      "ശരിയായ വിവരങ്ങൾ നൽകുക. ഫോൺ അല്ലെങ്കിൽ ഇമെയിൽ മാറ്റിയാൽ പുതിയ കോഡ് ആവശ്യപ്പെടുക.",
      "സ്ഥിരീകരിക്കാൻ കഴിഞ്ഞില്ല. വിവരങ്ങൾ പരിശോധിക്കുക അല്ലെങ്കിൽ പുതിയ കോഡ് ആവശ്യപ്പെടുക.",
      "ഇമെയിൽ സ്ഥിരീകരണം താൽക്കാലികമായി ലഭ്യമല്ല. നിലവിലെ അക്കൗണ്ടുകളും അതിഥി സൗകര്യങ്ങളും പ്രവർത്തിക്കുന്നു.",
      "നെറ്റ്‌വർക്ക് പിശക്. വീണ്ടും ശ്രമിക്കുക."
    ]
  };
  const keys = ["note","email","code","send","pending","forgot","resetTitle","phone","newPin","reset","back","done","enrollTitle","currentPin","confirm","verified","missing","failed","unavailable","network"];
  const get = id => document.getElementById(id);
  const val = id => (get(id)?.value || "").trim();
  let lang = "en", mode = "login", enabled = false, required = false, token = "", epoch = 0;
  let registerChallenge = null, resetChallenge = null, enrollChallenge = null;
  let verified = false, resetting = false;
  function translate(key) { return (words[lang] || words.en)[keys.indexOf(key)] || ""; }
  function setLanguage(next) {
    lang = Object.hasOwn(words,next) ? next : "en";
    document.querySelectorAll("[data-email-copy]").forEach(node => { node.textContent = translate(node.dataset.emailCopy); });
    document.querySelectorAll("[data-email-current-message]").forEach(node => { node.textContent = translate(node.dataset.emailCurrentMessage); });
  }
  function message(id, key) {
    const el = get(id);
    if (!el) return;
    el.dataset.emailCurrentMessage = key || "";
    el.textContent = key ? translate(key) : "";
    el.hidden = !key;
  }
  function show(id, visible) { if (get(id)) get(id).hidden = !visible; }
  function clearValues(ids) { ids.forEach(id => { if (get(id)) get(id).value = ""; }); }
  function clear() {
    epoch++;
    registerChallenge = resetChallenge = enrollChallenge = null;
    resetting = false;
    verified = false;
    token = "";
    clearValues(["auth-email","auth-email-code","reset-email","reset-phone","reset-code","reset-new-pin","enroll-email","enroll-code","enroll-current-pin"]);
    ["email-register-message","email-reset-message","email-enroll-message"].forEach(id => message(id,""));
    const form = get("farmer-auth-form");
    if (form) form.hidden = false;
    show("email-reset-form",false);
    show("email-enroll-panel",false);
    render();
  }
  function render() {
    const requires = mode === "register";
    show("email-register-section", enabled && requires && !resetting);
    show("email-feature-unavailable", required && !enabled && requires && !resetting);
    show("btn-email-forgot",enabled && !requires && !resetting);
    const email = get("auth-email"), code = get("auth-email-code");
    if (email) { email.required = enabled && requires && !resetting; email.disabled = !email.required; }
    if (code) { code.required = enabled && requires && !resetting; code.disabled = !code.required; }
    show("email-enroll-fields",!verified);
    show("email-verified-notice",verified);
    setLanguage(lang);
  }
  async function refreshStatus() {
    const version = epoch;
    try {
      const res = await fetch("/api/v1/auth/email/status",{cache:"no-store"});
      if (!res.ok) return;
      const data = await res.json();
      if (version !== epoch) return;
      enabled = data.enabled === true;
      required = data.required === true;
      render();
    } catch (_) { /* Existing login/guest UI remains usable. */ }
  }
  function onModeChange(next, language) {
    clear();
    mode = next === "register" ? "register" : "login";
    setLanguage(language);
    render();
    void refreshStatus();
  }
  async function post(path,body,authToken="") {
    const headers = {"Content-Type":"application/json"};
    if (authToken) headers.Authorization = "Bearer " + authToken;
    return fetch(path,{method:"POST",cache:"no-store",headers,body:JSON.stringify(body)});
  }
  function validPhone(phone) { return /^[6-9][0-9]{9}$/.test(phone); }
  function validEmail(id) { const el = get(id); return !!el && !!val(id) && el.checkValidity(); }
  async function requestCode(kind,btn) {
    const prefix = kind === "register" ? "auth" : kind;
    const email = val(prefix+"-email").toLowerCase();
    const phone = kind === "enroll" ? "" : val(prefix+"-phone");
    const currentPin = kind === "enroll" ? val("enroll-current-pin") : "";
    const msg = "email-"+kind+"-message";
    if (!enabled || !validEmail(prefix+"-email") || (kind !== "enroll" && !validPhone(phone)) ||
        (kind === "enroll" && (!token || !/^[0-9]{4,6}$/.test(currentPin)))) {
      message(msg,"missing"); return;
    }
    const version = epoch, boundToken = token;
    if(kind==="register")registerChallenge=null;
    if(kind==="reset")resetChallenge=null;
    if(kind==="enroll")enrollChallenge=null;
    clearValues([kind === "register" ? "auth-email-code" : kind+"-code"]);
    btn.disabled = true;
    try {
      const res = kind === "enroll"
        ? await post("/api/v1/auth/email/enroll/challenge",{email,current_pin:currentPin,preferred_language:lang},boundToken)
        : await post("/api/v1/auth/email/challenge",{email,phone,purpose:kind,preferred_language:lang});
      if(version !== epoch || (kind==="enroll" && token!==boundToken)) return;
      if(!res.ok) { message(msg,res.status===503?"unavailable":"failed"); return; }
      const data = await res.json();
      if(version!==epoch) return;
      if(!/^[A-Za-z0-9_-]{43}$/.test(data.challenge_id||"")) { message(msg,"failed"); return; }
      const bound = {id:data.challenge_id,email,phone};
      if(kind==="register")registerChallenge=bound;
      if(kind==="reset")resetChallenge=bound;
      if(kind==="enroll")enrollChallenge=bound;
      message(msg,"pending");
    }catch(_){if(version===epoch)message(msg,"network");}
    finally{btn.disabled=false;}
  }
  function prepareRegistration(payload) {
    if(payload.mode !== "register") return payload;
    if(!enabled) {
      if(required) { message("email-register-message","unavailable"); return null; }
      return payload;
    }
    const email = val("auth-email").toLowerCase(), code = val("auth-email-code");
    const c=registerChallenge;
    if(!c || c.email!==email || c.phone!==payload.phone || !/^[0-9]{8}$/.test(code)) {
      message("email-register-message","missing");return null;
    }
    return {...payload,email,code,challenge_id:c.id};
  }
  function startReset() {
    if(!enabled) return;
    const phone=val("auth-phone");
    clear();
    mode="login";resetting=true;
    if(get("farmer-auth-form"))get("farmer-auth-form").hidden=true;
    show("btn-email-forgot",false);show("email-reset-form",true);
    if(validPhone(phone))get("reset-phone").value=phone;
    get("reset-phone")?.focus();
  }
  async function submitReset(e) {
    e.preventDefault();
    const c=resetChallenge, email=val("reset-email").toLowerCase(), phone=val("reset-phone"), code=val("reset-code"), pin=val("reset-new-pin");
    if(!c||c.email!==email||c.phone!==phone||!/^[0-9]{8}$/.test(code)||!/^[0-9]{6}$/.test(pin)){
      message("email-reset-message","missing");return;
    }
    const version=epoch, btn=get("btn-email-reset-submit");
    btn.disabled=true;
    try{
      const res=await post("/api/v1/auth/email/reset",{email,phone,code,new_pin:pin,challenge_id:c.id,preferred_language:lang});
      if(version!==epoch)return;
      if(!res.ok){message("email-reset-message",res.status===503?"unavailable":"failed");return;}
      resetChallenge=null;clearValues(["reset-email","reset-phone","reset-code","reset-new-pin"]);
      message("email-reset-message","done");
    }catch(_){if(version===epoch)message("email-reset-message","network");}
    finally{btn.disabled=false;}
  }
  async function showProfile(authToken,language,demoReadOnly){
    clear();mode="login";setLanguage(language);
    if(!authToken||demoReadOnly)return;
    token=authToken;
    await refreshStatus();
    const version=epoch;
    if(!enabled||token!==authToken)return;
    try{
      const res=await fetch("/api/v1/auth/email/account",{cache:"no-store",headers:{Authorization:"Bearer "+authToken}});
      if(!res.ok||version!==epoch||token!==authToken)return;
      const data=await res.json();
      if(version!==epoch||token!==authToken)return;
      verified=data.verified===true;
      show("email-enroll-panel",true);render();
    }catch(_){/* No private enrollment UI when the state is unknown. */}
  }
  async function submitEnrollment(e){
    e.preventDefault();
    if(!enabled||!token||verified)return;
    const c=enrollChallenge,email=val("enroll-email").toLowerCase(),code=val("enroll-code"),currentPin=val("enroll-current-pin");
    if(!c||c.email!==email||!/^[0-9]{8}$/.test(code)||!/^[0-9]{4,6}$/.test(currentPin)){
      message("email-enroll-message","missing");return;
    }
    const version=epoch, boundToken=token, btn=get("btn-email-enroll-submit");
    btn.disabled=true;
    try{
      const res=await post("/api/v1/auth/email/enroll/confirm",{email,code,current_pin:currentPin,challenge_id:c.id,preferred_language:lang},boundToken);
      if(version!==epoch||token!==boundToken)return;
      if(!res.ok){message("email-enroll-message",res.status===503?"unavailable":"failed");return;}
      enrollChallenge=null;clearValues(["enroll-email","enroll-code","enroll-current-pin"]);verified=true;message("email-enroll-message","");render();
    }catch(_){if(version===epoch)message("email-enroll-message","network");}
    finally{btn.disabled=false;}
  }
  get("btn-email-register-code")?.addEventListener("click",e=>requestCode("register",e.currentTarget));
  get("btn-email-reset-code")?.addEventListener("click",e=>requestCode("reset",e.currentTarget));
  get("btn-email-enroll-code")?.addEventListener("click",e=>requestCode("enroll",e.currentTarget));
  get("btn-email-forgot")?.addEventListener("click",startReset);
  get("btn-email-reset-back")?.addEventListener("click",()=>get("auth-tab-login")?.click());
  get("email-reset-form")?.addEventListener("submit",submitReset);
  get("email-enroll-fields")?.addEventListener("submit",submitEnrollment);
  window.addEventListener("pagehide",clear);
  window.KhetEmailRecovery={
    onModeChange,setLanguage,prepareRegistration,showProfile,clear,
    getEpoch:()=>epoch,
    isCurrent:version=>version===epoch,
    registrationFailure:status=>message("email-register-message",status===503?"unavailable":"failed"),
  };
  setLanguage(document.documentElement.lang||"en");
  render();void refreshStatus();
})();
