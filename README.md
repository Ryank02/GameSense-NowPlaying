# GameSense NowPlaying
This SteelSeries GameSense App shows the artist and title from the current playing media, straight from Windows.

# Why?
I couldn't find a single project or a repo for a GameSense App that does this.  
So I decided to create it myself.  

# How?
I found out that there is a package for Python called [WinRT](https://github.com/pywinrt/pywinrt) that is able to interact with certain API's from Windows.  
After some Googling I found out that I should be able to use this to get media info from Windows, so I decided to give it a go.  
Knowing this, I used [this guide](https://patrickdesjardins.com/blog/git-to-steelseries-keyboard) by Patrick Desjardins to create a mostly functional Proof of Concept.  
However, due to my non-existant knowledge of Python, I had to resort to ChatGPT in order to get it to work properly.  
It works though, I'll use this as a base and learn as I go.

# Installation
For now there's no installer.  
I'd like to have some simple installer, which will come sometime in the future.  
I have a full-time job and a life next to this, so for now you'll have to do with these steps:

1. Install Python
2. Clone/Download this repository
3. Open a terminal window in the project folder
4. Run `pip install -r requirements.txt`
5. Run `python main.py`
6. Enjoy!

# Tested on
The SteelSeries Apex 7, connected to a desktop running Python 3.13.7 on Windows 11 24H2.

# Future steps
* Clean up the code a bit, as I think it's kind of messy.  
* Add a simple installer, as mentioned earlier.  
* Add a taskbar icon, with a shortcut to edit the config file and a exit button.
