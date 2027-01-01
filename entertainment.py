"""
JARVIS Entertainment Features - Games, jokes, meditation, trivia
"""

import random
import re

TRIVIA = [   # question, three options, the right one
    ("What is the capital of Australia?", ("Sydney", "Canberra", "Melbourne"), "Canberra"),
    ("Which planet is the largest?", ("Saturn", "Earth", "Jupiter"), "Jupiter"),
    ("How many continents are there?", ("five", "six", "seven"), "seven"),
    ("Which metal is liquid at room temperature?", ("mercury", "lead", "tin"), "mercury"),
    ("Who painted the Mona Lisa?", ("Michelangelo", "Leonardo da Vinci", "Raphael"), "Leonardo da Vinci"),
    ("What is the longest bone in the body?", ("femur", "humerus", "tibia"), "femur"),
    ("Which ocean is the biggest?", ("Atlantic", "Indian", "Pacific"), "Pacific"),
    ("Which country has the most people?", ("India", "China", "Indonesia"), "India"),
    ("What gas do plants take in?", ("oxygen", "carbon dioxide", "nitrogen"), "carbon dioxide"),
    ("How many players does a cricket team field?", ("nine", "ten", "eleven"), "eleven"),
    ("Which is the smallest prime number?", ("one", "two", "three"), "two"),
    ("What does CPU stand for?", ("central processing unit", "computer power unit", "core program unit"),
     "central processing unit"),
]
SECRETS = ["an apple", "an elephant", "a bicycle", "a cloud", "a guitar", "a pyramid", "a submarine", "a candle",
           "a penguin", "a volcano", "an umbrella", "a robot"]
RIDDLES = [
    ("I speak without a mouth and hear without ears. What am I?", "an echo"),
    ("What has keys but can't open locks?", "a piano"),
    ("I'm tall when I'm young and short when I'm old. What am I?", "a candle"),
    ("What gets wet while drying?", "a towel"),
    ("What has hands but can't clap?", "a clock"),
    ("The more you take, the more you leave behind. What are they?", "footsteps"),
]
WORDS = """apple eagle engine energy yellow window water river rabbit tiger rocket table elephant train night tree
earth house island dragon garden number radio orange ocean nest turtle ladder rain needle lemon north hotel lamp
pencil light tower road desert thunder rice egg guitar ring green no one yogurt yak kite king knife idea ink
mango moon music flame forest fish umbrella uncle violin village wolf summer silver banana bridge zebra quiet
quilt jungle jacket insect igloo opera onion panda castle candle cloud dolphin diamond hammer honey""".split()

class Entertainment:
    def __init__(self):
        self.jokes = self.load_jokes()
    
    def load_jokes(self):
        return [
            "Why did the scarecrow win an award? Because he was outstanding in his field!",
            "I told my computer I needed a break, and now it won't stop sending me Kit-Kat ads.",
            "Why don't scientists trust atoms? Because they make up everything!",
            "What do you call a fake noodle? An impasta!",
            "Why did the math book look so sad? Because it had too many problems!",
            "I'm reading a book about anti-gravity. It's impossible to put down!",
            "Did you hear about the guy who invented Lifesavers? He made a mint!",
            "Where do boats go when they're sick? To the dock!",
            "What do you call a bear with no teeth? A gummy bear!",
            "Why did the cookie go to the doctor? Because it felt crumbly!",
        ]
    
    def tell_joke(self):
        """Tell a random joke"""
        joke = random.choice(self.jokes)
        return f"😂 {joke}"
    
    def play_trivia(self):
        """One question: listens for your answer and marks it"""
        question, options, right = random.choice(TRIVIA)
        letter = "abc"[options.index(right)]
        said = self.ask(f"{question} A, {options[0]}. B, {options[1]}. Or C, {options[2]}?")
        if not said:
            return f"Time's up. It was {right}."
        picked = re.fullmatch(r"(?:(?:option|letter|answer|is|it's|its|the) )*([abc])\W*", said)
        if right.lower() in said or (picked and picked[1] == letter):
            return f"Correct! It's {right}."
        return f"Not quite. It was {right}."

    def play_twenty_questions(self):
        """You ask yes or no questions; the AI answers about a secret thing"""
        from ai import ask_groq
        secret = random.choice(SECRETS)
        said = self.ask("I'm thinking of a thing. Ask me yes or no questions, or guess. Say give up to stop.")
        for turn in range(1, 21):
            if not said or re.search(r"\b(?:give up|stop|quit|exit)\b", said):
                return f"It was {secret}."
            if re.search(rf"\b{re.sub('^an? ', '', secret)}\b", said):
                return f"Yes! It was {secret}. You got it in {turn}."
            answer = ask_groq(f"We are playing twenty questions. The secret is {secret}. The player says: \"{said}\". "
                              "Reply with only one of: Yes. / No. / Sometimes. / Ask me a yes or no question.", 200)
            if not answer:
                return f"I've lost my connection to the AI, so let's stop there. It was {secret}."
            if turn == 20:
                break
            left = 20 - turn
            said = self.ask(f"{answer}{f' {left} left.' if left in (10, 5, 3, 2, 1) else ''}")
        return f"That's twenty. It was {secret}."

    def meditation(self):
        """Guided meditation"""
        return """🧘 Guided Meditation - Close your eyes and breathe:

1. Breathe in slowly for 4 counts...
2. Hold for 4 counts...
3. Breathe out slowly for 4 counts...
4. Hold for 4 counts...

Repeat this 5 times. Focus on your breathing. Let thoughts pass like clouds.
Imagine a peaceful place - mountains, beach, or forest. Stay there for a moment."""
    
    def riddle(self):
        """Ask a riddle, wait for your answer, then tell you"""
        question, answer = random.choice(RIDDLES)
        said = self.ask(question)
        if said and answer.split()[-1] in said:
            return f"Yes! It's {answer}."
        return f"{'Good try. ' if said else ''}It's {answer}."

    def word_game(self):
        """Word chain: each word starts with the last letter of the one before"""
        used = [random.choice(WORDS)]
        prompt = f"Word chain. Say a word that starts with the last letter of mine. My word is {used[0]}."
        for score in range(20):
            said = self.ask(prompt)
            word = (re.findall(r"[a-z]+", said) or [""])[-1]
            need = used[-1][-1]
            if not word or word in ("stop", "quit", "exit"):
                return f"Game over. You scored {score}."
            if word[0] != need or word in used:
                return f"{word} {'was already used' if word in used else f'does not start with {need.upper()}'}. You scored {score}."
            used.append(word)
            mine = next((w for w in random.sample(WORDS, len(WORDS)) if w[0] == word[-1] and w not in used), None)
            if not mine:
                return f"I can't think of one. You win, with {score + 1}!"
            used.append(mine)
            prompt = f"{mine}."
        return "Twenty words each. Let's call it a draw!"

    @staticmethod
    def ask(question, tries=3):
        """Say something and wait for the answer (about 15 seconds). '' if there was none."""
        from utils import speak
        from voice import listen
        speak(question)
        for _ in range(tries):
            if said := listen():
                return said.lower().strip()
        return ""


entertainment = Entertainment()
