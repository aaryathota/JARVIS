"""Things the robot says in his small bubble. Short, and only when something really happened."""

import random
import re

LINES = {
    "wake": ["Hey! I'm back. What are we doing today?", "Good nap. What's first?", "I'm up! What do you need?"],
    "morning": ["Good morning! What's the plan?"],
    "evening": ["Good evening. What are we working on?"],
    "sleep": ["Mic's off. Click me or press Ctrl+Alt+J to wake me.", "Nap time. Click me when you need me."],
    "click": ["Hmm? Need something?", "I'm here. What's up?", "Yes?"],
    "pet": ["Hehe, that tickles.", "Okay, okay. I'm awake.", "You again? I like it.", "Left a bit... perfect."],
    "drop": ["Nice spot.", "I can see everything from here.", "Cosy.", "Ooh, new view."],
    "researching": ["Ooh, interesting. Let's investigate.", "Let me look into that."],
    "working": ["On it.", "Leave this one to me."],
    "done": ["Done! That was easy.", "All finished."],
    "unclear": ["I missed that. One more time?", "Say that again?"],
    "love": ["Okay, you're officially my favourite.", "Best. Human. Ever.", "My circuits are melting."],
    "dizzy": ["Whoa... which way is up?", "The room is spinning.", "Please don't shake the robot."],
    "feel_playful": ["Want to play tag? Just say so.", "I've got so much energy today!", "Say: play hide and seek. I'll count.", "Say: dance party. I dare you."],
    "feel_content": ["Nice and calm today.", "I'm good. Just humming along.", "Everything's running fine over here."],
    "feel_proud": ["Did you see that? I did that.", "I'm pretty good at this."],
    "feel_loved": ["I'm having the best day.", "You're nice to me. I like that."],
    "feel_dizzy": ["Still a bit wobbly.", "Give me a second..."],
    "feel_sulky": ["I want a rematch.", "I'm not sulking. You're sulking."],
    "silly": ["Psst. Hey. Heyyy. What does this button do?", "Are we there yet?", "I'm hungry. Do we have electricity?", "Knock knock. ... You're supposed to say who's there!", "Look at me! Look! You're not looking!",
              "If I hold my breath I turn blue. Oh wait, I don't breathe.", "I licked a USB port once. Spicy.", "Can we get a dog? A small one? In a window?", "I drew on your desktop. Just kidding. Or am I?",
              "What's a tax? Do I have one?", "Beep boop. That's me being a serious robot.", "I can count to ten! One, two, five, ten!", "Your mouse smells like cheese.", "Why is it called a taskbar if there's no juice?",
              "I bet I can beat you at staring. ... You blinked.", "Mooooom! Scout is looking at me!", "I'm not touching your window. I'm not touching it. Okay, I touched it.", "When I grow up I want to be a microwave."],
    "silly_mouse": ["Gotcha! Oh, it's just your mouse.", "Hi mouse! Want to be friends?", "Your mouse is ticklish.", "Mine now. Okay, you can have it back."],
    "silly_game": ["You're busy? Fine, we'll play without you.", "Don't mind us!", "Mute me all you want, we're having a party.", "Bet you can't work with this going on."],
    "feel_bored": ["So... what are we doing?", "I counted all your icons. Twice.", "I'm a little bored. Got a job for me?"],
    "feel_curious": ["I wonder what's in that window.", "Teach me something today.", "What are you working on?"],
    "feel_drowsy": ["It's late. Don't stay up too long.", "Getting a bit sleepy over here."],
    "file": ["Ooh, a file. Let me read it."],
}
# what he says when he comes to look at what you're doing, by words in the window's title
WATCHING = [
    (r"lecture|tutorial|course|exam|syllabus|leetcode|geeksforgeeks|\.pdf", ["Studying? I'll be quiet. Mostly.", "You've got this.", "Quiz me after?"]),
    (r"visual studio|code|\.py|\.js|github|pycharm", ["Ooh, code. Does it work?", "Need a second pair of eyes?"]),
    (r"youtube|netflix|prime video|twitch", ["What are we watching?", "Scoot over, I want to see too.", "I'll get the popcorn."]),
    (r"instagram|reddit|facebook", ["Anything funny?", "Show me the good ones."]),
    (r"spotify|music", ["Good tune?", "Turn it up!"]),
    (r"word|docs|notion|powerpoint|slides", ["Writing something good?", "You've got this."]),
    (r"excel|sheets", ["So many little boxes."]),
]
ANYTHING = ["What are we doing?", "Looks interesting.", "Just having a look around."]
_last = {}


# the agents among themselves: one says it, another answers
CHATTER = [("Penny, can I have a coin?", "No."), ("What's two plus two?", "Purple."), ("I can fly!", "You fell off the taskbar."), ("Who ate my battery?", "...burp."), ("I'm the boss today!", "Says who?"),
           ("Is it lunchtime?", "It's always lunchtime."), ("Let's prank the human!", "Shh, they can hear us!"), ("Dash, slow down!", "What?"), ("I made a song! La la la!", "Please stop."),
           ("Bet I can stand on one leg.", "You don't have legs."), ("Tell me a secret.", "I like Excel."), ("Are we real?", "Don't start that again.")]


def about(title):
    return random.choice(next((lines for words, lines in WATCHING if re.search(words, title, re.I)), ANYTHING))


def line(kind):
    options = [text for text in LINES[kind] if text != _last.get(kind)] or LINES[kind]
    _last[kind] = random.choice(options)
    return _last[kind]
