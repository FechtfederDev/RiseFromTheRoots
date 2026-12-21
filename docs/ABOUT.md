# About Rise from the Roots

![Rise from the Roots logo](images/logo.png)
![Rise from the Roots in game](images/hero.jpg)

**[Watch the trailer on YouTube](https://youtu.be/Fg3yckIPKwU)** (1:30)

[![Watch the trailer](images/video-trailer.jpg)](https://youtu.be/Fg3yckIPKwU)

Rise from the Roots (RfR) is a graphics and UI update for Return to the Roots, built on the current nightly. I don't see RfR as an alternative to RttR but as an extension of it, and if you like it, I'd love to keep developing it with the community.

RfR uses the gameplay core of [Return to the Roots](https://github.com/Return-To-The-Roots/s25client/) and reworks much of what surrounds it. I replaced many of the environment graphics with my own. The building graphics, which define the style of the game, are upscaled with an image model that runs on your computer. The gameplay is unchanged.

My goal was to make the game prettier and more accessible without taking anything away from veterans. That's why many of the new options can be switched off individually. I deliberately haven't touched the settlers and animals yet. That is a large piece of work of its own.

No original graphics come with RfR: the setup creates the upscaled building graphics on your computer from your own copy of The Settlers II Gold Edition. Requirements, installation and known limits are in the [guide](../release/README.md).

## What's new?

### Graphics

**Easy to compare**  
Under the hood it is still the original RttR. Press F5 at any time to switch between the old and the new graphics and compare them directly.

![The same scene side by side, original and RfR](images/comparison.jpg)

**Upscaled assets**  
For every building of every nation and for some decorative objects I wrote an individual recipe that tells the model how to upscale that particular graphic. The setup also recomputes the 21 loading screens.

**Self-made assets**  
Not every graphic could be upscaled in a sensible way, so in many cases I chose to redesign them. Trees, rocks, bushes, fields, flags, signs and border stones as well as windmill sails, charcoal piles and the catapult are my own interpretations, built as 3D models and brought into the game. That adds up to more than 1,000 new game graphics. The ground textures are new as well and based on free textures.

![Original and RfR: landscape in greenland, wasteland and winter world](images/landscapes.jpg)

**Shaders**  
All effects run in real time on the graphics card.
- **Water:** How lively the water is depends on the size of the body of water and on the shore. There are also swells, surf and spray around rocks, reflections, rivers and swamps, wakes behind ships, drift ice in winter and toxic water in the wasteland. Fish in the water show you where there is still something to catch.
- **Fire and lava:** new fire and smoke, animated lava. Nearby buildings and objects glow in the light of the lava.
- **Light:** one global sun for all objects. Buildings, trees, rocks and decoration cast matching shadows, walls are lit according to the position of the sun, and cloud shadows drift across the map. Buildings, plants and ground have their own colour grading for each landscape.
- **Landscape:** softer transitions between types of ground, detail textures, rounder and more detailed roads, grass and ground decoration.

![Original and RfR: light, water and fire](images/light-water-fire.jpg)

### User interface

**Main menu**  
The main menu has been reworked and some elements have moved. You can pick maps from a table or visually from map previews. There are also smaller comfort features, above all fewer clicks, a nicer campaign screen and a new loading screen with a progress display. All of this is optional: you can also play with the new graphics and the old interface.

![Main menu, old and new](images/main-menu.jpg)

![Map selection as a gallery](images/map-gallery.jpg)

**Map window**  
The in-game map is now computed from the new textures, which gives it a much higher resolution.

![Map window, before and after](images/map-window.jpg)

**Economy view**  
The economy view quickly shows you where things are stuck in your realm. You can see at a glance how busy your roads and workplaces are. Highlight single workplaces or whole production chains, follow the flow of goods and find bottlenecks. You can see what your workplaces need, and it is easier to adjust the distribution of goods and the transport order. Optional.

[![Watch the video: the economy view](images/video-economy.jpg)](https://youtu.be/DfltyVzMYcM)

**Military view**  
The military view shows you at a glance how your military buildings are manned. You can spot weaknesses in your defence, see which buildings threaten you and plan attacks. You also control the coin supply and the behaviour of your soldiers directly from here. Optional.

[![Watch the video: the military view](images/video-military.jpg)](https://youtu.be/XjWnfXRZQxs)

**Mailbox**  
New messages pop up as a notification for a few seconds. The reworked mailbox sorts messages by category. Optional.

![New mailbox and notification](images/mailbox.jpg)

**More satisfying victories**  
After a victory, the game shows you the whole match on the map as a 30-second time lapse, so you can watch your borders gradually take over the entire map. There are more detailed game statistics, too. Optional.

[![Watch the video: the time lapse after a victory](images/video-victory.jpg)](https://youtu.be/-3lMy2uaPsY)

![Statistics](images/statistics.jpg)

### Multiplayer compatibility with RttR
Because the gameplay is unchanged, RfR stays multiplayer-compatible with RttR. You can play with friends who use the regular RttR as long as everyone has the same RttR version. Each player sees their own graphics.

![The same multiplayer lobby: Bob joined with Return to the Roots, Alice hosts with Rise from the Roots](images/multiplayer-lobby.jpg)

### Babylonian soldiers
Until now the Babylonians had no soldiers of their own and used the Roman models. There is, however, an unfinished set of Babylonian soldiers by Spikeone on [GitHub](https://github.com/Spikeone/rttr_babylonian/tree/master/SingleGraphics/). With Spikeone's agreement, I tried my hand at animating them and brought them into the game.

![Babylonian soldiers](images/babylonian-soldiers.gif)

### Asset Converter
You don't like a building? With the Asset Converter you can recompute individual buildings yourself, adjust the description the model works from, compare up to six variants with the original and swap the best one into your game. If one turned out particularly well, you can share its recipe entry, a plain text file without any image: see [CONTRIBUTING.md](../CONTRIBUTING.md).

![Asset Converter: original, current version and new variant of the Babylonian iron smelter](images/asset-converter.jpg)

## Development

### Developed with agents

RfR was made with a lot of AI, and I want to be open about that. The code was developed entirely with Claude Code, and FLUX.2-klein upscales the building graphics. My role was to decide what gets made and to steer the quality in every respect: looks, presentation, function and code. In short, harness engineering. I put a lot of effort into making it feel not like an AI product but like something crafted with heart and soul.

### Development philosophy
- Prettier and more accessible, but still recognisable at its core, much like a remaster.
- The mod only shows information the game already provides, though it may make it easier to reach.
- To make the game easier to use, the main aim is to reduce the number of clicks.
- Visual changes to the original game should always be optional.
- When in doubt, readability wins over lavish effects.
- Vendor-independent: no platform-exclusive technology such as DirectX or DLSS.
- The game mechanics stay untouched, and the game has to remain network-compatible with RttR. Developing the gameplay further is up to the RttR team.

### Contributing

You like my project, you'd like us as a community to create a modernised version of The Settlers II, and you want to take part? I'd be delighted. Here are some good places to start:
- Not all assets are perfect yet. The game comes with the Asset Converter, which lets you do your own conversions. If you submit improved recipes, we can create high-quality upscales of all assets for the whole community, for RfR as well as for future projects.
- You have good ideas for features or visuals that would suit the mod, or other improvements such as performance optimisations? Feel free to open a PR, as long as it carries the idea of the mod forward. Since the project was developed with agents, I recommend using coding agents as well. I expect to release my agent harness in a few weeks. It includes basic quality tests and gives agents the right tools for the job.
- Remastering the settlers themselves is planned for the future. What I'm missing is a likeable model of a basic settler. If you are good at 3D modelling and can design a settler full of life, that would help the project a lot.

### Architecture

RfR is loosely coupled to RttR. I only touch the RttR code to attach my own modules: about 3,000 lines have been changed or added in 116 existing RttR files, mostly narrow hooks. Everything else, about 180,000 lines, is new code in separate files. Game logic, savegames, replays and networking are unchanged. All changes are kept as a patch series on top of the current RttR version. In the long run, an open interface in RttR might be a possibility.

![Diagram of the software architecture](images/architecture.png)

## Roadmap

1. Fix bugs in the game and the setup that get in the way of playing properly, and optimise performance where needed.
2. Finish some open points in graphics and UI.
3. Release the agent harness so that the community can contribute to the project and carry it forward.
4. Create a settler model and gradually turn all settlers into high-quality figures with smoother animations.

Besides these plans, I will try to update RfR within a few days whenever a new RttR nightly is released, so that it stays network-compatible with RttR. If the mod is well received, an auto-updater may follow.

---

*Images labelled "Original" or "Return to the Roots" show graphics from The Settlers II for comparison. The Babylonian buildings are artwork of Return to the Roots (GPL-2.0-or-later). The rights to The Settlers II and its graphics belong to Ubisoft. Rise from the Roots is a non-commercial fan project and is not affiliated with Ubisoft.*
